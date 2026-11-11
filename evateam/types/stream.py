"""Streaming event contracts for one assistant turn, plus a pure assembler.

A provider adapter yields :data:`StreamEvent` items; :func:`assemble` folds one
turn back into an :class:`AssistantMessage`. The assembler does no I/O, applies no
retry policy and knows nothing about the loop, so it stays reusable — and
deletable — on its own.

Ordering caveat: events do not carry a global sequence number, so the assembled
content is normalized to ``thinking`` → ``text`` → ``tool_call`` (ordered by the
call's ``index``) rather than reproducing the model's original interleaving.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import Field

from ._base import ContractModel
from .chat import (
    AssistantMessage,
    ContentBlock,
    StopReason,
    TextBlock,
    ThinkingBlock,
    ToolCallBlock,
    Usage,
)
from .errors import ErrorKind, ProviderError

__all__ = [
    "MessageStart",
    "MessageStop",
    "StreamError",
    "StreamEvent",
    "TextDelta",
    "ThinkingDelta",
    "ToolCallArgsDelta",
    "ToolCallEnd",
    "ToolCallStart",
    "UsageDelta",
    "assemble",
]


class MessageStart(ContractModel):
    """First event of a turn."""

    type: Literal["message_start"] = "message_start"
    message_id: str | None = None
    model: str | None = None


class TextDelta(ContractModel):
    type: Literal["text_delta"] = "text_delta"
    text: str


class ThinkingDelta(ContractModel):
    type: Literal["thinking_delta"] = "thinking_delta"
    text: str


class ToolCallStart(ContractModel):
    """A tool call begins. ``index`` orders calls within the turn."""

    type: Literal["tool_call_start"] = "tool_call_start"
    id: str
    name: str
    index: int = Field(default=0, ge=0)


class ToolCallArgsDelta(ContractModel):
    """A fragment of the call's JSON arguments; concatenate fragments per call."""

    type: Literal["tool_call_args_delta"] = "tool_call_args_delta"
    id: str
    fragment: str
    index: int = Field(default=0, ge=0)


class ToolCallEnd(ContractModel):
    """The call's arguments are complete."""

    type: Literal["tool_call_end"] = "tool_call_end"
    id: str
    index: int = Field(default=0, ge=0)


class UsageDelta(ContractModel):
    """A running usage snapshot; a later snapshot replaces an earlier one."""

    type: Literal["usage_delta"] = "usage_delta"
    usage: Usage


class MessageStop(ContractModel):
    """Last event of a turn. ``usage`` here is final and authoritative."""

    type: Literal["message_stop"] = "message_stop"
    stop_reason: StopReason
    usage: Usage | None = None


class StreamError(ContractModel):
    """Terminal failure event. Serialized form of :class:`ProviderError`."""

    type: Literal["error"] = "error"
    message: str
    kind: ErrorKind = "unknown"
    retryable: bool = False
    provider: str | None = None
    model: str | None = None
    status_code: int | None = None
    request_id: str | None = None

    @classmethod
    def from_error(cls, error: ProviderError) -> StreamError:
        return cls(
            message=error.message,
            kind=error.kind,
            retryable=error.retryable,
            provider=error.provider,
            model=error.model,
            status_code=error.status_code,
            request_id=error.request_id,
        )

    def to_error(self) -> ProviderError:
        return ProviderError(
            self.message,
            kind=self.kind,
            provider=self.provider,
            model=self.model,
            status_code=self.status_code,
            request_id=self.request_id,
            retryable=self.retryable,
        )


type StreamEvent = Annotated[
    MessageStart
    | TextDelta
    | ThinkingDelta
    | ToolCallStart
    | ToolCallArgsDelta
    | ToolCallEnd
    | UsageDelta
    | MessageStop
    | StreamError,
    Field(discriminator="type"),
]


@dataclass
class _PendingCall:
    index: int
    id: str | None = None
    name: str | None = None
    fragments: list[str] = field(default_factory=list)


def assemble(events: Iterable[StreamEvent]) -> AssistantMessage:
    """Fold one turn's events into a single :class:`AssistantMessage`.

    Raises:
        ValueError: the stream is structurally incomplete (no ``message_stop``, a
            tool call that never started, or one that changed id mid-stream).
        ProviderError: the stream carried a :class:`StreamError`.
    """
    text: list[str] = []
    thinking: list[str] = []
    calls: dict[int, _PendingCall] = {}
    usage: Usage | None = None
    stop_reason: StopReason | None = None
    message_id: str | None = None
    model: str | None = None

    for event in events:
        if isinstance(event, MessageStart):
            message_id = event.message_id
            model = event.model
        elif isinstance(event, TextDelta):
            text.append(event.text)
        elif isinstance(event, ThinkingDelta):
            thinking.append(event.text)
        elif isinstance(event, ToolCallStart):
            call = calls.setdefault(event.index, _PendingCall(index=event.index))
            _claim_id(call, event.id)
            call.name = event.name
        elif isinstance(event, ToolCallArgsDelta):
            call = calls.setdefault(event.index, _PendingCall(index=event.index))
            _claim_id(call, event.id)
            call.fragments.append(event.fragment)
        elif isinstance(event, ToolCallEnd):
            call = calls.get(event.index)
            if call is None or call.id is None:
                raise ValueError(f"tool_call_end for unknown call index {event.index}")
            _claim_id(call, event.id)
        elif isinstance(event, UsageDelta):
            usage = event.usage
        elif isinstance(event, MessageStop):
            stop_reason = event.stop_reason
            if event.usage is not None:
                usage = event.usage
        elif isinstance(event, StreamError):
            raise event.to_error()
        else:  # pragma: no cover - closed union, but keep the failure explicit
            raise TypeError(f"unknown stream event: {type(event).__name__}")

    if stop_reason is None:
        raise ValueError("stream ended without a message_stop event")

    blocks: list[ContentBlock] = []
    if thinking:
        blocks.append(ThinkingBlock(text="".join(thinking)))
    if text:
        blocks.append(TextBlock(text="".join(text)))
    for index in sorted(calls):
        blocks.append(_finish_call(calls[index]))

    return AssistantMessage(
        id=message_id,
        model=model,
        content=blocks,
        stop_reason=stop_reason,
        usage=usage,
    )


def _claim_id(call: _PendingCall, call_id: str) -> None:
    if call.id is not None and call.id != call_id:
        raise ValueError(
            f"tool call index {call.index} changed id mid-stream: {call.id!r} -> {call_id!r}"
        )
    call.id = call_id


def _finish_call(call: _PendingCall) -> ToolCallBlock:
    if call.id is None or call.name is None:
        raise ValueError(f"tool call {call.index} never received a tool_call_start event")

    raw = "".join(call.fragments)
    arguments: dict[str, Any] = {}
    parse_error: str | None = None
    if raw.strip():
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as exc:
            parse_error = str(exc)
        else:
            if isinstance(decoded, dict):
                arguments = decoded
            else:
                parse_error = (
                    f"tool arguments must decode to a JSON object, got {type(decoded).__name__}"
                )

    return ToolCallBlock(
        id=call.id,
        name=call.name,
        arguments=arguments,
        raw_arguments=raw or None,
        parse_error=parse_error,
    )
