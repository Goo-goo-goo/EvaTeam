"""Cutting oversized tool results down to a pointer.

Free -- no model call -- but it writes: the full text goes to the store before a
shorter version replaces it in place.
"""

from __future__ import annotations

from contracts.chat import Message, ToolMessage, ToolResultBlock
from plugins.context.default.store import OutputStore

__all__ = ["prune_tool_results"]


def prune_tool_results(
    transcript: list[Message],
    *,
    chars: int,
    store: OutputStore | None,
) -> list[Message]:
    """Return a copy with tool results longer than ``chars`` shortened.

    New messages rather than in-place edits: a ``Message`` is shared with any
    round that snapshotted this transcript, and mutating it would rewrite history
    that is already over.

    Without a store nothing is shortened. Text that cannot be saved is not taken
    away -- overflowing a window is a smaller problem than output that vanished.
    """
    if store is None:
        return transcript

    pruned: list[Message] = []
    for message in transcript:
        if not isinstance(message, ToolMessage):
            pruned.append(message)
            continue

        blocks = []
        for block in message.content:
            if not isinstance(block, ToolResultBlock) or len(block.content) <= chars:
                blocks.append(block)
                continue

            shortened = store.shorten(block.tool_call_id, block.content, budget=chars)
            blocks.append(
                block
                if shortened == block.content
                else block.model_copy(update={"content": shortened})
            )
        pruned.append(message.model_copy(update={"content": blocks}))
    return pruned
