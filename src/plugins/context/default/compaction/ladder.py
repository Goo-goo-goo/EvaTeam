"""The order in which a full transcript gets smaller.

Four stages, cheapest first. Each one runs only if the one before it did not
already bring the transcript under the threshold, so a session that needs one
stage never pays for the rest:

1. **Collapse** old tool trajectories. Free, and drops whole messages.
2. **Prune** what is left of the oversized results. Free, but writes to disk.
3. **Offload** images older than the retained tail. Free.
4. **Summarise** the oldest safe range. Costs a model call.

Collapse runs before prune on purpose: it deletes whole results, and storing the
middle of one that is about to disappear wastes the write.

Above the emergency line the free stages are skipped: a summary is about to
swallow the range anyway, so trimming inside it only costs a disk write.
"""

from __future__ import annotations

from collections.abc import Callable

from contracts.chat import Message
from plugins.context.default.compaction.budget import Budget, CompressionConfig
from plugins.context.default.compaction.collapse import collapse_turns
from plugins.context.default.compaction.images import KEEP_RECENT, offload_images
from plugins.context.default.compaction.prune import prune_tool_results
from plugins.context.default.compaction.summarize import Summarizer, summarize_to_fit
from plugins.context.default.store import OutputStore
from runtime.meter import estimate_transcript

__all__ = ["Compact"]


class Compact:
    """Shrinks a transcript to fit a model's window."""

    def __init__(
        self,
        budget: Budget,
        store: OutputStore | None = None,
        *,
        keep_recent_images: int = KEEP_RECENT,
    ) -> None:
        self.budget = budget
        self.store = store
        self.keep_recent_images = keep_recent_images

    @property
    def config(self) -> CompressionConfig:
        return self.budget.config

    def run(
        self,
        transcript: list[Message],
        *,
        summarize: Summarizer | None = None,
        measure: Callable[[list[Message]], int] | None = None,
        before: Callable[[list[Message]], None] | None = None,
    ) -> list[Message]:
        """Return the transcript the next request should be built from."""
        if not self.budget.active:
            return transcript

        size = measure or estimate_transcript
        below = self.budget.threshold
        if size(transcript) < below:
            return transcript

        # Announced only once pressure is real, so a hook can snapshot what is
        # about to change without running on every request.
        if before is not None:
            before(transcript)

        if size(transcript) >= self.budget.emergency and summarize is not None:
            return self._summarise(transcript, summarize, size, below)

        compacted = collapse_turns(transcript, keep_turns=self.config.keep_turns)
        if size(compacted) < below:
            return compacted

        compacted = prune_tool_results(
            compacted, chars=self.budget.prune_chars, store=self.store
        )
        if size(compacted) < below:
            return compacted

        compacted = offload_images(compacted, keep_recent=self.keep_recent_images)
        if size(compacted) < below:
            return compacted

        if self.config.strategy != "summarize" or summarize is None:
            return compacted

        return self._summarise(compacted, summarize, size, below)

    def _summarise(
        self,
        transcript: list[Message],
        summarize: Summarizer,
        size: Callable[[list[Message]], int],
        below: int,
    ) -> list[Message]:
        return summarize_to_fit(
            transcript,
            summarize=summarize,
            below=below,
            retain_tokens=self.budget.retain,
            retries=self.config.retries,
            measure=size,
        )
