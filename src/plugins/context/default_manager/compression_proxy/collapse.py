"""Dropping the tool trajectories of old turns.

A finished turn leaves a lot behind: the assistant's reasoning, every tool call it
made, and every result those returned. Once the turn is a few exchanges old, the
model rarely needs any of it -- what still matters is what the user asked for and
what came of it.

This stage keeps exactly that and throws the rest away. It makes no model call and
produces the same output for the same input, which is why it belongs before the
summariser: a transcript that fits after collapsing never needs to pay for a
summary.

Two rules keep the result valid for a provider:

* a tool call and its result are dropped together, so no dangling result is left
  behind;
* the newest turns are never touched -- the model just did that work.
"""

from __future__ import annotations

from contracts.chat import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolCallBlock,
    ToolMessage,
    UserMessage,
)

__all__ = ["collapse_turns", "merge_same_role"]

#: Turns left untouched at the end of the transcript.
KEEP_TURNS = 3


def collapse_turns(transcript: list[Message], *, keep_turns: int = KEEP_TURNS) -> list[Message]:
    """Strip tool traffic from every turn older than the last ``keep_turns``.

    A turn starts at a user message. Everything before the cut is kept only where
    it carries lasting meaning: the system prompt, what was asked, and any
    assistant text. Tool calls and their results go.

    The result alternates roles: dropping a turn's middle can leave two assistant
    messages or two user messages in a row, and providers dislike both, so
    neighbours of the same role are merged into one carrying both contents.

    Tool messages are a role of their own and survive in the untouched turns --
    the protocol requires each call to be answered. Alternation therefore holds
    everywhere except across a live tool exchange.

    Returns a new list; the caller's transcript is never edited in place.
    """
    starts = [i for i, message in enumerate(transcript) if isinstance(message, UserMessage)]
    if not starts:
        return transcript
    if keep_turns <= 0:
        cutoff = len(transcript)          # nothing is recent enough to keep
    elif len(starts) <= keep_turns:
        return transcript
    else:
        cutoff = starts[len(starts) - keep_turns]
    collapsed: list[Message] = []

    for index, message in enumerate(transcript[:cutoff]):
        if isinstance(message, ToolMessage):
            continue                       # its call is dropped with it

        if isinstance(message, AssistantMessage) and message.tool_calls:
            # Keep whatever the model said around the calls; only the calls go.
            kept = [block for block in message.content if not isinstance(block, ToolCallBlock)]
            if not kept:
                continue
            collapsed.append(message.model_copy(update={"content": kept}))
            continue

        collapsed.append(message)

    return merge_same_role([*collapsed, *transcript[cutoff:]])


def merge_same_role(messages: list[Message]) -> list[Message]:
    """Fold consecutive messages of one role into a single message.

    Content order is preserved exactly; only the boundary disappears. The earlier
    message keeps its metadata, which is what the provider reads for role, stop
    reason and so on.
    """
    merged: list[Message] = []
    for message in messages:
        previous = merged[-1] if merged else None
        mergeable = (
            previous is not None
            and type(previous) is type(message)
            and not isinstance(message, SystemMessage)
        )
        if mergeable:
            merged[-1] = previous.model_copy(
                update={"content": [*previous.content, *message.content]}
            )
            continue
        merged.append(message)
    return merged
