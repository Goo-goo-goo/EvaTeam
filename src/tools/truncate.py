"""Cutting tool output down to something a context window can hold.

Two limits, whichever is hit first: 2000 lines or 50KB. Whole lines only, so a
model never quotes half a line as if it were whole.

``keep="head"`` serves ``read`` (which resumes with ``offset``); ``keep="tail"``
serves ``bash`` (where the error is on the last line). The notice that explains
the cut belongs to the caller, because only it knows how to continue.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_LINES",
    "Truncation",
    "format_size",
    "truncate",
]


DEFAULT_MAX_LINES = 2000
DEFAULT_MAX_BYTES = 50 * 1024


@dataclass(frozen=True, slots=True)
class Truncation:
    """What survived, and enough to say what did not.

    An empty ``content`` together with ``truncated`` means a single line was
    larger than the whole budget -- no line-based cut can help, so the caller
    should point at ``sed`` / ``head -c`` instead.
    """

    content: str
    truncated: bool
    total_lines: int
    output_lines: int


def format_size(num_bytes: int) -> str:
    """``1536`` -> ``1.5KB``, for notices."""
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f}KB"
    return f"{num_bytes / (1024 * 1024):.1f}MB"


def truncate(
    text: str,
    *,
    max_lines: int = DEFAULT_MAX_LINES,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep: Literal["head", "tail"] = "head",
) -> Truncation:
    lines = text.split("\n")
    total_lines = len(lines)
    if total_lines <= max_lines and len(text.encode("utf-8")) <= max_bytes:
        return Truncation(text, False, total_lines, total_lines)

    ordered = lines if keep == "head" else list(reversed(lines))
    kept: list[str] = []
    used = 0
    for line in ordered:
        if len(kept) >= max_lines:
            break
        cost = len(line.encode("utf-8")) + (1 if kept else 0)
        if used + cost > max_bytes:
            break
        kept.append(line)
        used += cost

    if not kept and keep == "tail":
        # The last line alone overflows. Keep its tail: for a build log the end
        # is where the failure is, and half a line still names the error.
        tail = lines[-1].encode("utf-8")[-max_bytes:]
        return Truncation(tail.decode("utf-8", errors="replace"), True, total_lines, 1)

    if keep == "tail":
        kept.reverse()
    return Truncation("\n".join(kept), True, total_lines, len(kept))
