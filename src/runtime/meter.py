"""Counting tokens without shipping a tokenizer.

The number has one job: decide whether a conversation is near its context limit.
For that, a fixed density estimate is enough -- the Harness's own meter uses the
same 4-chars-per-token density and the same per-block and per-role overheads.

What makes it accurate is not the heuristic but :meth:`TokenMeter.observe`: every
response reports the exact ``input_tokens`` it was billed for, so after the first
call the meter stops guessing about the prefix and only estimates what was
appended since. A resumed session starts guessing again, which is correct -- the
envelope changed.
"""

from __future__ import annotations

import json

from contracts.chat import ImageBlock, Message, ThinkingBlock, Usage
from utils.token_estimate import estimate_tokens

__all__ = ["TokenMeter", "estimate_message", "estimate_transcript"]


#: JSON framing and type tags around one content block.
_BLOCK_OVERHEAD = 4

#: Role field added to every message.
_ROLE_OVERHEAD = 4

#: What one image is assumed to cost. The real price belongs to the provider's
#: route and is not knowable here; this is high enough that an image-heavy
#: conversation reaches the threshold, and ``observe`` replaces the guess with
#: billed reality after the first call.
_IMAGE_TOKENS = 1000


def estimate_message(message: Message) -> int:
    """Tokens one message is likely to cost in the request."""
    tokens = _ROLE_OVERHEAD
    for block in message.content:
        if isinstance(block, ImageBlock):
            # Priced whole: its bytes are not transmitted as text, so measuring
            # the reference would report a few tokens for something that costs
            # a thousand.
            tokens += _IMAGE_TOKENS
            continue

        if isinstance(block, ThinkingBlock):
            # Reasoning is kept in the log for the reader, but the provider
            # never receives it again, so it costs nothing in the next request.
            continue

        text = getattr(block, "text", None) or getattr(block, "content", None)
        if isinstance(text, str):
            tokens += estimate_tokens(text) + _BLOCK_OVERHEAD
            continue

        # Tool calls carry their payload in ``arguments``; anything else falls
        # back to its JSON form, which is what the provider actually transmits.
        arguments = getattr(block, "arguments", None)
        if isinstance(arguments, dict) and arguments:
            tokens += (
                estimate_tokens(json.dumps(arguments, ensure_ascii=False, sort_keys=True))
                + _BLOCK_OVERHEAD
            )
        else:
            tokens += _BLOCK_OVERHEAD
    return tokens


def estimate_transcript(transcript: list[Message]) -> int:
    return sum(estimate_message(message) for message in transcript)


class TokenMeter:
    """Estimates a transcript's size, corrected by what the provider reported.

    ``observe`` is called after a request with the ``input_tokens`` the provider
    billed and how many messages were sent. From then on the meter prices that
    prefix exactly and only estimates what came after, which is the same trick
    the Harness's meter plays with its durable log.

    One meter per session: the anchor describes one conversation, and reusing it
    across sessions would report a number for a transcript that was never sent.
    """

    def __init__(self) -> None:
        self._anchor_count = 0
        self._anchor_tokens = 0

    def observe(self, usage: Usage, message_count: int) -> None:
        """Record a provider-reported total for the first ``message_count`` messages."""
        if not message_count or usage.input_tokens <= 0:
            return
        self._anchor_count = message_count
        self._anchor_tokens = usage.input_tokens

    def measure(self, transcript: list[Message]) -> int:
        """Best estimate of what this transcript will cost as a request."""
        if self._anchor_count and len(transcript) >= self._anchor_count:
            tail = transcript[self._anchor_count :]
            return self._anchor_tokens + estimate_transcript(tail)
        return estimate_transcript(transcript)

    def reset(self) -> None:
        """Drop the anchor, e.g. after compaction rewrote earlier messages."""
        self._anchor_count = 0
        self._anchor_tokens = 0
