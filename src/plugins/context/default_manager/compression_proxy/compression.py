"""Context compaction: sizing, measurement, pruning and summarising.

Everything the strategy needs lives here, so the manager above it stays a thin
lifecycle object. The shape follows DeepSeek Harness's compaction backend:

1. **Measure.** Price each message; if the total is under
   ``threshold_ratio × budget`` nothing changes and no work is done.
2. **Prune (free).** Cut oversized tool results down to a bounded head, a
   ``middle pruned`` marker and a bounded tail. No model call.
3. **Re-measure.** Trimming often relieves enough pressure to skip summarising
   entirely -- that is the point of doing it first.
4. **Summarise.** Replace the oldest safe range with one summary message,
   retrying while the transcript stays over the threshold.

Two constraints are structural, not policy:

* **A tool call and its result are one unit.** A range may never end between an
  assistant turn that requested tools and the tool message answering it; the
  provider rejects a transcript that leaves a call unanswered.
* **The system message is never compacted.** Providers cache that prefix, and the
  conversation is anchored to it.

The model call is injected rather than imported: this module never talks to a
provider. Pass ``summarize=None`` and the strategy stops after pruning.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from contracts.chat import (
    AssistantMessage,
    Message,
    SystemMessage,
    ToolMessage,
    ToolResultBlock,
    UserMessage,
)
from contracts.errors import ToolError
from plugins.context.default_manager.compression_proxy.collapse import collapse_turns
from runtime.fs.workspace import Workspace
from runtime.meter import estimate_message, estimate_transcript

__all__ = [
    "CompressionConfig",
    "Summarizer",
    "collapse_turns",
    "compact",
    "estimated_tokens",
    "measure",
    "select_compaction_range",
]


class CompressionConfig(BaseModel):
    """Sizing for compaction, with the numbers the Harness backend ships.

    ``threshold_ratio``  start compacting at this share of the window (0.8)
    ``retain_ratio``     leave this share untouched when a summary pass runs (0.16)
    ``prune_tokens``     per tool result, the size it is cut down to first
    ``retries``          summary attempts before giving up (1)
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    threshold_ratio: float = Field(
        default=0.8,
        gt=0,
        le=1,
        description="Share of the context window at which compaction starts.",
    )
    retain_ratio: float = Field(
        default=0.16,
        ge=0,
        lt=1,
        description="Share of the window kept verbatim when summarising.",
    )
    emergency_ratio: float = Field(
        default=0.95,
        gt=0,
        le=1,
        description=(
            "Share of the window at which the cheap stages are skipped: pruning "
            "a result that will be dropped anyway does not help."
        ),
    )
    keep_turns: int = Field(
        default=3,
        ge=0,
        description="Newest turns the trajectory collapse never touches.",
    )
    prune_tokens: int = Field(
        default=1000,
        gt=0,
        description="Size a pruned tool result is cut down to, head and tail kept.",
    )
    retries: int = Field(
        default=1,
        ge=0,
        description="Summary attempts before giving up on reaching the threshold.",
    )
    strategy: Literal["truncate", "summarize"] = Field(
        default="summarize",
        description=(
            "'truncate' prunes tool results only. 'summarize' also replaces the "
            "oldest safe range with one summary, when a summariser is supplied."
        ),
    )

    @model_validator(mode="after")
    def _check_ratios(self) -> Self:
        if self.emergency_ratio < self.threshold_ratio:
            raise ValueError(
                "emergency_ratio must not be below threshold_ratio; compression "
                "would start past the point where it is supposed to escalate"
            )
        if self.retain_ratio >= self.threshold_ratio:
            raise ValueError(
                "retain_ratio must stay below threshold_ratio, or the retained "
                "tail would leave nothing to compact"
            )
        return self


#: Condenses a stretch of conversation into prose. Injected by the caller.
type Summarizer = Callable[[list[Message]], str]


#: Placed between the retained head and tail of a pruned result.
_PRUNE_MARKER = "\n\n[... middle pruned ...]\n\n"

#: Same, but pointing at where the full result was written. Used whenever a
#: workspace is available: the transcript is the only copy of what a tool said,
#: so cutting it without saving first would be permanent.
_PRUNE_MARKER_WITH_PATH = "\n\n[... middle pruned; full result at {path} ...]\n\n"

#: Tool call ids come from the model, so they may contain path separators.
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")

#: Wraps what a summariser returns so the model can tell it apart from a turn the
#: user actually typed.
_SUMMARY_PREFIX = "Summary of the earlier conversation:\n\n{summary}"

#: Characters per token, used only to turn a token budget into the character
#: budget a pruned result is cut to. Character budgets are not token budgets --
#: the meter decides whether pressure was actually relieved.
_CHARS_PER_TOKEN = 4


def compact(
    transcript: list[Message],
    *,
    budget_tokens: int,
    config: CompressionConfig | None = None,
    summarize: Summarizer | None = None,
    workspace: Workspace | None = None,
    measure: Callable[[list[Message]], int] | None = None,
    offload: Callable[[list[Message]], list[Message]] | None = None,
) -> list[Message]:
    """Return the transcript the next request should be built from.

    Three regimes, by how much of the window is already spent:

    * under ``threshold_ratio`` -- nothing happens. Most sessions live here.
    * between ``threshold_ratio`` and ``emergency_ratio`` -- the free stages run
      in order, stopping as soon as the transcript fits: collapse old tool
      trajectories, prune oversized results, offload old images.
    * at or above ``emergency_ratio`` -- the free stages are skipped and the
      oldest safe range is summarised directly. Pruning a result that a summary
      is about to swallow only costs a disk write.

    Collapse runs before pruning on purpose: it deletes whole results, and
    spilling the middle of one that is about to disappear wastes the write.

    ``workspace`` lets pruned results be spilled under ``<state_dir>/pruned/``
    with their path left in the marker, so the model can read the full text back.
    Without one, pruning is lossy.

    ``measure`` overrides the built-in estimate, for a caller holding a
    :class:`~runtime.meter.TokenMeter` corrected by real provider usage.
    """
    config = config or CompressionConfig()
    if budget_tokens <= 0:
        return transcript

    size = measure or estimated_tokens
    threshold = int(budget_tokens * config.threshold_ratio)
    if size(transcript) < threshold:
        return transcript

    if size(transcript) >= int(budget_tokens * config.emergency_ratio) and summarize:
        return _summarise(
            transcript, budget_tokens=budget_tokens, config=config, summarize=summarize, size=size
        )

    # Step 1: drop the tool traffic of turns the model is done with. Free.
    compacted = collapse_turns(transcript, keep_turns=config.keep_turns)
    if size(compacted) < threshold:
        return compacted

    # Step 2: shrink what is left of the oversized results. Free, but writes.
    compacted = _prune_tool_results(compacted, config, workspace)
    if size(compacted) < threshold:
        return compacted

    # Step 3: replace images older than the retained tail with a pointer. Free.
    if offload is not None:
        compacted = offload(compacted)
        if size(compacted) < threshold:
            return compacted

    # Step 4: still over -- condense the oldest safe range.
    if config.strategy != "summarize" or summarize is None:
        return compacted

    return _summarise(
        compacted, budget_tokens=budget_tokens, config=config, summarize=summarize, size=size
    )


def _summarise(
    transcript: list[Message],
    *,
    budget_tokens: int,
    config: CompressionConfig,
    summarize: Summarizer,
    size: Callable[[list[Message]], int],
) -> list[Message]:
    """Replace the oldest safe range with one summary, re-measuring each pass."""
    threshold = int(budget_tokens * config.threshold_ratio)
    retain_tokens = int(budget_tokens * config.retain_ratio)

    for _ in range(config.retries + 1):
        span = select_compaction_range(transcript, retain_tokens=retain_tokens)
        if span is None:
            # Nothing safe left to replace: the remainder is one indivisible
            # round, or only the tail is over budget. Stop rather than cut
            # through a tool pair.
            break
        transcript = _summarise_span(transcript, *span, summarize)
        if size(transcript) < threshold:
            break

    return transcript


def measure(transcript: list[Message]) -> list[int]:
    """Estimated tokens for each message, in order.

    Per-message rather than one total: choosing what to compact needs to know
    where the weight is, and a running tail budget has to accumulate from the end.

    Delegates to :mod:`runtime.meter` so compaction and the session meter can
    never disagree about how big a transcript is -- they did, by nearly 2x, while
    this module carried its own character-count copy.
    """
    return [estimate_message(message) for message in transcript]


def estimated_tokens(transcript: list[Message]) -> int:
    return estimate_transcript(transcript)


def select_compaction_range(
    transcript: list[Message],
    *,
    retain_tokens: int,
) -> tuple[int, int] | None:
    """Inclusive index range safe to replace with a summary, or ``None``.

    Walks back from the end accumulating a tail worth ``retain_tokens``, then
    moves the cut forward until the kept prefix answers every tool call it makes
    and the system message stays out of it.
    """
    if not transcript:
        return None

    sizes = measure(transcript)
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


def _balanced_prefixes(transcript: list[Message]) -> list[bool]:
    """``balanced[k]`` is True when ``transcript[:k]`` answers every call it makes.

    Cutting there leaves no assistant turn whose tool results sit on the other
    side of the cut, which is what keeps the remaining prefix valid for the
    provider.
    """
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


def _prune_tool_results(
    transcript: list[Message],
    config: CompressionConfig,
    workspace: Workspace | None,
) -> list[Message]:
    """Return a copy with oversized tool results shortened.

    New messages rather than in-place edits: a ``Message`` is shared with any
    round that snapshotted this transcript, and mutating it would rewrite history
    that is already over.

    With a workspace, the full text is saved first and the marker carries its
    path. If that save fails the result is left whole: losing the middle of a
    tool's output to a full disk is not a trade this function makes.
    """
    budget = config.prune_tokens * _CHARS_PER_TOKEN

    pruned: list[Message] = []
    for message in transcript:
        if not isinstance(message, ToolMessage):
            pruned.append(message)
            continue

        blocks = []
        for block in message.content:
            if not isinstance(block, ToolResultBlock) or len(block.content) <= budget:
                blocks.append(block)
                continue

            saved = (
                _save_pruned(workspace, block.tool_call_id, block.content)
                if workspace is not None
                else None
            )
            if workspace is not None and saved is None:
                blocks.append(block)  # could not preserve it, so do not cut it
                continue

            marker = (
                _PRUNE_MARKER_WITH_PATH.format(path=saved)
                if saved is not None
                else _PRUNE_MARKER
            )
            blocks.append(
                block.model_copy(update={"content": _shorten(block.content, budget, marker)})
            )
        pruned.append(message.model_copy(update={"content": blocks}))
    return pruned


def _save_pruned(workspace: Workspace, call_id: str, text: str) -> str | None:
    """Write a pruned result and return its workspace-relative path, or ``None``."""
    relative = f"{workspace.config.state_dir}/pruned/{_file_name(call_id)}.txt"
    try:
        workspace.write_text(relative, text)
    except (OSError, ToolError):
        return None
    return relative


def _file_name(call_id: str) -> str:
    """A call id made safe for a file name; the model supplies it."""
    cleaned = _UNSAFE.sub("_", call_id).strip("._")
    return cleaned[:64] or "result"


def _summarise_span(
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
    marker = UserMessage.from_text(_SUMMARY_PREFIX.format(summary=summary))
    return [*transcript[:start], marker, *transcript[end + 1 :]]


def _shorten(content: str, budget: int, marker: str) -> str:
    """Head, marker, tail -- or the content unchanged when it already fits."""
    if len(content) <= budget:
        return content

    room = max(0, budget - len(marker))
    head = content[: room // 2]
    tail = content[-(room - room // 2) :] if room else ""
    return f"{head}{marker}{tail}"
