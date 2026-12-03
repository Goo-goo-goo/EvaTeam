"""The OpenAI-compatible adapter.

Most providers speak this shape, so one adapter covers OpenAI, DeepSeek, Qwen
and anything else serving ``/chat/completions``.

**Retries happen here**, not in the loop. A retry is a transport concern: the
request is byte-for-byte identical, it is the same model, and only the network or
the server was at fault. The loop has no better information and would otherwise
have to duplicate the policy -- or multiply it, if both retried.

What is *not* retried: any failure the error marks non-retryable. A bad key, a
malformed request and an oversized context all repeat identically, so trying
again only wastes the caller's time. The loop keeps one special case of its own
-- ``context_overflow`` -- because recovering from it means compacting first.

Every failure leaves as a :class:`~contracts.errors.ProviderError`, classified so
the loop can tell "try again" from "stop".
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import openai
from openai import AsyncOpenAI

from contracts.chat import (
    AssistantMessage,
    ImageBlock,
    Message,
    StopReason,
    TextBlock,
    ThinkingBlock,
    ToolCallBlock,
    ToolChoice,
    ToolMessage,
    ToolResultBlock,
    ToolSpec,
    Usage,
)
from contracts.errors import ProviderError
from runtime.provider.provider import BaseProvider, InferenceConfig, ProviderConfig

__all__ = ["OpenAIProvider"]


#: First retry waits about this long; each attempt doubles it.
BASE_BACKOFF = 1.0

#: Ceiling for one wait. A server asking for longer is capped rather than obeyed
#: indefinitely.
MAX_BACKOFF = 30.0


#: Which wire names mean "the model is done".
_STOP: dict[str, StopReason] = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "content_filter": "content_filter",
}

#: HTTP status to error kind, for the ones worth naming.
_STATUS: dict[int, str] = {
    400: "invalid_request",
    401: "auth",
    403: "auth",
    404: "invalid_request",
    408: "timeout",
    413: "context_overflow",
    429: "rate_limit",
}


class OpenAIProvider(BaseProvider):
    """Talks to any service exposing OpenAI's chat-completions API."""

    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._client = AsyncOpenAI(
            api_key=config.api_key.get_secret_value(),
            base_url=config.base_url,
            timeout=config.timeout,
            # Ours, not the SDK's: the policy stays visible and testable, and two
            # layers of retry would multiply rather than add.
            max_retries=0,
            default_headers=config.extra_headers or None,
        )

    async def close(self) -> None:
        await self._client.close()

    async def chat(
        self,
        model: str,
        inference_config: InferenceConfig,
        *,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        tool_choice: ToolChoice = "auto",
        on_delta: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> AssistantMessage:
        """Send one request and return the complete reply.

        The request always streams. That is not only for the caller's benefit:
        a stream reports the first token as soon as it exists, and the pieces are
        assembled here into the same ``AssistantMessage`` a blocking call would
        have produced. ``on_delta`` receives the text as it arrives; pass ``None``
        and nothing is reported, which is what a script wants.

        ``on_reasoning`` receives reasoning tokens (``reasoning_content`` on
        DeepSeek-style endpoints). They are kept in a ``ThinkingBlock``, apart
        from the answer, and are never sent back on the next request.

        Tool calls are never reported as deltas -- they arrive as fragments of an
        id, a name and a JSON string, and half of one is not useful to anyone.
        They appear, complete, on the returned message.
        """
        request: dict[str, Any] = {
            "model": model,
            "messages": [_message(m) for m in messages],
            "stream": True,
            # Without this a streaming response reports no usage at all, and the
            # meter would have nothing to anchor on.
            "stream_options": {"include_usage": True},
        }
        if tools:
            request["tools"] = [_tool(t) for t in tools]
            request["tool_choice"] = _tool_choice(tool_choice)
        if self.config.extra_body:
            request.update(self.config.extra_body)

        return await self._stream(request, model, on_delta, on_reasoning)

    async def _stream(
        self,
        request: dict[str, Any],
        model: str,
        on_delta: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None,
    ) -> AssistantMessage:
        """Read the stream to its end, retrying only before anything was sent out.

        Once a delta has reached the caller it cannot be taken back: a retry would
        repeat the text. So a failure after that point is final, even when the
        error itself looks retryable.
        """
        attempt = 0
        while True:
            sent = False

            def report(text: str) -> None:
                nonlocal sent
                sent = True
                if on_delta is not None:
                    on_delta(text)

            def report_reasoning(text: str) -> None:
                nonlocal sent
                sent = True
                if on_reasoning is not None:
                    on_reasoning(text)

            try:
                return await self._read(request, model, report, report_reasoning)
            except openai.APIError as exc:
                failure = _error(exc, self.config.name, model)
                retryable = failure.retryable and not sent
                if not retryable or attempt >= self.config.max_retries:
                    raise failure from exc
                await asyncio.sleep(self._backoff(attempt, failure.retry_after))
                attempt += 1

    async def _read(
        self,
        request: dict[str, Any],
        model: str,
        report: Callable[[str], None],
        report_reasoning: Callable[[str], None],
    ) -> AssistantMessage:
        """Consume one stream and assemble the message it describes."""
        stream = await self._client.chat.completions.create(**request)

        reasoning: list[str] = []
        text: list[str] = []
        calls: dict[int, dict[str, str]] = {}
        finish: str | None = None
        usage: Usage | None = None
        answered: str | None = None

        async for chunk in stream:
            if getattr(chunk, "usage", None) is not None:
                usage = _usage(chunk.usage)
            if getattr(chunk, "model", None):
                answered = chunk.model
            if not chunk.choices:
                continue

            choice = chunk.choices[0]
            delta = choice.delta

            # Providers disagree on the field name; both mean "thinking, not
            # answering". Anything else that lands here is not a string and is
            # ignored rather than trusted.
            thought = getattr(delta, "reasoning_content", None) or getattr(
                delta, "reasoning", None
            )
            if isinstance(thought, str) and thought:
                reasoning.append(thought)
                report_reasoning(thought)

            if delta.content:
                text.append(delta.content)
                report(delta.content)

            for fragment in delta.tool_calls or ():
                slot = calls.setdefault(fragment.index, {"id": "", "name": "", "args": ""})
                if fragment.id:
                    slot["id"] = fragment.id
                if fragment.function is not None:
                    slot["name"] += fragment.function.name or ""
                    slot["args"] += fragment.function.arguments or ""

            if choice.finish_reason:
                finish = choice.finish_reason

        return _assembled(
            text="".join(text),
            reasoning="".join(reasoning),
            calls=calls,
            finish=finish,
            usage=usage,
            model=answered or model,
        )

    @staticmethod
    def _backoff(attempt: int, retry_after: float | None) -> float:
        """Wait what the server asked for, else exponential with jitter.

        The jitter is what keeps several sessions that failed together from
        retrying together.
        """
        if retry_after is not None:
            return min(retry_after, MAX_BACKOFF)
        delay = min(BASE_BACKOFF * (2**attempt), MAX_BACKOFF)
        return delay * random.uniform(0.8, 1.2)


# -- request: our messages to the wire -------------------------------------- #


def _message(message: Message) -> dict[str, Any]:
    """One internal message in OpenAI's shape."""
    if isinstance(message, ToolMessage):
        # One wire message per result: the wire has no multi-result message.
        results = [b for b in message.content if isinstance(b, ToolResultBlock)]
        return {
            "role": "tool",
            "tool_call_id": results[0].tool_call_id if results else "",
            "content": "\n".join(b.content for b in results),
        }

    text, images = _parts(message)
    payload: dict[str, Any] = {"role": message.role}

    if images:
        payload["content"] = [
            {"type": "text", "text": text} if text else None,
            *(
                {
                    "type": "image_url",
                    "image_url": {"url": _image_url(image), "detail": image.detail},
                }
                for image in images
            ),
        ]
        payload["content"] = [part for part in payload["content"] if part]
    else:
        payload["content"] = text

    if isinstance(message, AssistantMessage) and message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": call.raw_arguments
                    or json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call in message.tool_calls
        ]
    return payload


def _parts(message: Message) -> tuple[str, list[ImageBlock]]:
    texts = []
    images = []
    for block in message.content:
        if isinstance(block, TextBlock):
            texts.append(block.text)
        elif isinstance(block, ImageBlock):
            images.append(block)
    # Thinking is kept out of the wire on purpose: it is the model's scratch
    # work, not part of the conversation it should read back.
    return "\n".join(texts), images


def _image_url(image: ImageBlock) -> str:
    """The wire form of one image.

    A local path is read and inlined here rather than at ingestion: the log keeps
    a path, which stays small, and the bytes only exist for the length of a
    request.
    """
    source = image.source
    if source.kind == "url":
        return source.value

    mime = source.mime_type or "image/png"
    if source.kind == "base64":
        return f"data:{mime};base64,{source.value}"

    try:
        data = Path(source.value).read_bytes()
    except OSError as exc:
        raise ProviderError(
            f"cannot read image {source.value!r}: {exc}",
            kind="invalid_request",
        ) from exc
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _tool(spec: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": spec.parameters,
        },
    }


def _tool_choice(choice: ToolChoice) -> Any:
    if isinstance(choice, str):
        return choice
    return {"type": "function", "function": {"name": choice.name}}


# -- response: the wire back to ours ---------------------------------------- #


def _assembled(
    *,
    text: str,
    reasoning: str,
    calls: dict[int, dict[str, str]],
    finish: str | None,
    usage: Usage | None,
    model: str,
) -> AssistantMessage:
    """Turn the pieces a stream delivered into one message."""
    blocks: list[Any] = []
    # Thinking precedes the answer it produced, which is also the order the UI
    # replays it in.
    if reasoning:
        blocks.append(ThinkingBlock(text=reasoning))
    if text:
        blocks.append(TextBlock(text=text))

    for index in sorted(calls):
        slot = calls[index]
        raw = slot["args"] or "{}"
        try:
            arguments = json.loads(raw)
            parse_error = None
        except json.JSONDecodeError as exc:
            # Keep the turn usable: the loop answers with an error result so the
            # model can correct its own malformed call.
            arguments = {}
            parse_error = str(exc)
        blocks.append(
            ToolCallBlock(
                id=slot["id"],
                name=slot["name"],
                arguments=arguments,
                raw_arguments=raw,
                parse_error=parse_error,
            )
        )

    return AssistantMessage(
        content=blocks,
        stop_reason=_STOP.get(finish or "", None),
        usage=usage,
        model=model,
    )


def _usage(raw: Any) -> Usage | None:
    if raw is None:
        return None
    cached = getattr(getattr(raw, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return Usage(
        input_tokens=raw.prompt_tokens or 0,
        output_tokens=raw.completion_tokens or 0,
        cache_read_tokens=cached,
    )


# -- errors ------------------------------------------------------------------ #


def _error(exc: openai.APIError, provider: str, model: str) -> ProviderError:
    """Classify a failure so the loop can decide whether to try again."""
    if isinstance(exc, openai.APITimeoutError):
        return ProviderError(str(exc), kind="timeout", provider=provider, model=model)

    if isinstance(exc, openai.APIConnectionError):
        return ProviderError(str(exc), kind="connection", provider=provider, model=model)

    if isinstance(exc, openai.APIStatusError):
        status = exc.status_code
        kind = _STATUS.get(status, "server" if status >= 500 else "unknown")
        message = str(getattr(exc, "message", "") or exc)
        if status == 400 and _looks_like_overflow(message):
            kind = "context_overflow"
        return ProviderError(
            message,
            kind=kind,  # type: ignore[arg-type]
            provider=provider,
            model=model,
            status_code=status,
            request_id=getattr(exc, "request_id", None),
            retry_after=_retry_after(exc),
        )

    return ProviderError(str(exc), provider=provider, model=model)


def _looks_like_overflow(message: str) -> bool:
    """Whether a 400 means "too long" rather than "malformed".

    Providers word this differently and none of them give it a status code, so
    the phrase is the only signal. Getting it wrong is not fatal: the loop's
    overflow path compacts and retries once, which a malformed request survives
    by failing again.
    """
    lowered = message.lower()
    return "context" in lowered and any(
        word in lowered for word in ("length", "window", "overflow", "maximum")
    )


def _retry_after(exc: openai.APIStatusError) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    raw = headers.get("retry-after")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None
