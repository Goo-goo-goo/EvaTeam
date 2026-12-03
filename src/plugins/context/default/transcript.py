"""Small operations on a transcript that more than one stage needs."""

from __future__ import annotations

from contracts.chat import Message, SystemMessage

__all__ = ["merge_same_role"]


def merge_same_role(messages: list[Message]) -> list[Message]:
    """Fold consecutive messages of one role into a single message.

    Providers expect a conversation to alternate, and both the intake path and the
    trajectory collapse can break that: instructions arrive just before the user's
    own words, and dropping a turn's tool traffic can leave two assistant turns
    back to back.

    Content order is preserved exactly; only the boundary disappears. The earlier
    message keeps its metadata, which is what the provider reads for role and
    stop reason.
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
