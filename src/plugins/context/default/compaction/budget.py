"""How much of the window is spent, and what that means.

Every decision in compaction is a comparison against one of four numbers derived
from the same input -- the model's input window. Keeping them in one place is
what stops the ladder from comparing against a threshold it half-remembers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = ["Budget", "CompressionConfig"]


class CompressionConfig(BaseModel):
    """Sizing for compaction, with the numbers the Harness backend ships."""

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
            "Share of the window at which the free stages are skipped: pruning a "
            "result that will be dropped anyway does not help."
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
            "'truncate' stops after the free stages. 'summarize' also replaces "
            "the oldest safe range with one summary, when a summariser is given."
        ),
    )

    @model_validator(mode="after")
    def _check_ratios(self) -> "CompressionConfig":
        if self.emergency_ratio < self.threshold_ratio:
            raise ValueError(
                "emergency_ratio must not be below threshold_ratio; compaction "
                "would start past the point where it is supposed to escalate"
            )
        if self.retain_ratio >= self.threshold_ratio:
            raise ValueError(
                "retain_ratio must stay below threshold_ratio, or the retained "
                "tail would leave nothing to compact"
            )
        return self


@dataclass(frozen=True)
class Budget:
    """One window, and the four lines drawn inside it."""

    tokens: int | None
    config: CompressionConfig

    @property
    def active(self) -> bool:
        """Whether a window is known at all. Without one, nothing is compacted."""
        return bool(self.tokens and self.tokens > 0)

    @property
    def threshold(self) -> int:
        """Where compaction starts."""
        return int((self.tokens or 0) * self.config.threshold_ratio)

    @property
    def emergency(self) -> int:
        """Where the free stages are skipped."""
        return int((self.tokens or 0) * self.config.emergency_ratio)

    @property
    def retain(self) -> int:
        """How much recent history a summary pass leaves verbatim."""
        return int((self.tokens or 0) * self.config.retain_ratio)

    @property
    def prune_chars(self) -> int:
        """Characters one tool result is cut down to. A character budget, not a
        token budget -- see :mod:`plugins.context.default.compaction.prune`."""
        return self.config.prune_tokens * 4
