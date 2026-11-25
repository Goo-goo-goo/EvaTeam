"""Replacing old images with a text pointer.

An image costs what the provider charges for it, usually far more than the same
characters of text. Once the model has moved past a turn the picture buys nothing
and can push a long conversation over the limit on its own.
"""

from contracts.chat import ImageBlock, Message, TextBlock

__all__ = ["KEEP_RECENT", "offload_images"]

#: Images left alone, counted per image rather than per message.
KEEP_RECENT = 2

_OMITTED = "[image omitted: {name} at {value}{detail}]"


def offload_images(
    transcript: list[Message], *, keep_recent: int = KEEP_RECENT
) -> list[Message]:
    """Drop every image older than the last ``keep_recent``, leaving a pointer.

    Returns a new list: a message is shared with any round that snapshotted this
    transcript, so editing one in place would rewrite history.
    """
    found = [
        (message_index, block_index)
        for message_index, message in enumerate(transcript)
        for block_index, block in enumerate(message.content)
        if isinstance(block, ImageBlock)
    ]
    if len(found) <= keep_recent:
        return transcript

    stale = set(found[: len(found) - keep_recent])
    result = []
    for message_index, message in enumerate(transcript):
        blocks = [
            _as_text(block)
            if (message_index, block_index) in stale
            else block
            for block_index, block in enumerate(message.content)
        ]
        result.append(
            message
            if blocks == message.content
            else message.model_copy(update={"content": blocks})
        )
    return result


def _as_text(block: ImageBlock) -> TextBlock:
    source = block.source
    name = source.value.rsplit("/", 1)[-1] or source.value
    detail = f" ({source.kind}{', ' + source.mime_type if source.mime_type else ''})"
    return TextBlock(text=_OMITTED.format(name=name, value=source.value, detail=detail))
