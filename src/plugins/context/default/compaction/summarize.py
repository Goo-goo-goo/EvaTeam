"""Replacing the oldest safe stretch of conversation with one summary.

The last resort, and the only stage that costs a model call. Two rules make the
result still valid for a provider:

* the replaced range never starts at the system prompt, and never ends inside a
  tool call/results pair;
* the most recent share of the window is left verbatim, because that is what the
  model is still working on.
"""

from __future__ import annotations

from collections.abc import Callable

from contracts.chat import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolMessage,
    ToolResultBlock,
    UserMessage,
)
from runtime.meter import estimate_message

__all__ = ["Summarizer", "replace_span", "select_range", "summarize_to_fit"]


#: Condenses a stretch of conversation into prose. Injected, never imported: this
#: package does not talk to a model.
type Summarizer = Callable[[list[Message]], str]

#: Wraps what a summariser returns so the model can tell it apart from a turn the
#: user actually typed.
_PREFIX = "<compacted-summary>\n{summary}\n</compacted-summary>"


def select_range(
    transcript: list[Message],
    *,
    retain_tokens: int,
) -> tuple[int, int] | None:
    """Inclusive index range safe to replace, or ``None`` when there is none.

    Walks back from the end accumulating a tail worth ``retain_tokens``, then
    moves the cut forward until the kept prefix answers every tool call it makes
    and the system message stays out of it.
    """
    if not transcript:
        return None

    sizes = [estimate_message(message) for message in transcript]
    first = 1 if isinstance(transcript[0], SystemMessage) else 0

    keep_from = len(transcript)
    accumulated = 0
    for index in range(len(transcript) - 1, first - 1, -1):
        accumulated += sizes[index]
        keep_from = index
        if accumulated >= retain_tokens:
            break

    balanced = _balanced_prefixes(transcript)
    while keep_from > first and not balanced[keep_from]:
        keep_from -= 1

    if keep_from <= first:
        return None
    return first, keep_from - 1


def replace_span(
    transcript: list[Message],
    start: int,
    end: int,
    summarize: Summarizer,
) -> list[Message]:
    """Replace ``transcript[start:end+1]`` with one summary message.

    The span is already safe: it starts after the system message and its prefix
    answers every tool call it makes, so nothing left behind dangles.
    """
    summary = summarize(transcript[start : end + 1]).strip()
    marker = UserMessage.from_text(_PREFIX.format(summary=summary))
    return [*transcript[:start], marker, *transcript[end + 1 :]]


def summarize_to_fit(
    transcript: list[Message],
    *,
    summarize: Summarizer,
    below: int,
    retain_tokens: int,
    retries: int,
    measure: Callable[[list[Message]], int],
) -> list[Message]:
    """Summarise the oldest safe range until the transcript fits or runs out."""
    for _ in range(retries + 1):
        span = select_range(transcript, retain_tokens=retain_tokens)
        if span is None:
            # Nothing safe left: the remainder is one indivisible round, or only
            # the tail is over budget. Stop rather than cut through a tool pair.
            break
        transcript = replace_span(transcript, *span, summarize)
        if measure(transcript) < below:
            break
    return transcript


def _balanced_prefixes(transcript: list[Message]) -> list[bool]:
    """``balanced[k]`` is True when ``transcript[:k]`` answers every call it makes."""
    calls = 0
    results = 0
    balanced = [True]
    for message in transcript:
        if isinstance(message, AssistantMessage):
            calls += len(message.tool_calls)
        elif isinstance(message, ToolMessage):
            results += sum(
                1 for block in message.content if isinstance(block, ToolResultBlock)
            )
        balanced.append(calls == results)
    return balanced
