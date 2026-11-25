"""Keeping oversized tool output out of the context window.

Modelled on DeepSeek Harness's spill policy. A result that does not fit is
written to a file inside the workspace and replaced by a head/tail preview plus a
locator, so the model can read the rest with ``read`` or search it with ``grep``
instead of losing it.

Three rules, each one a fallback:

1. **Spill first.** Full text goes to ``<state_dir>/spill/<call id>.txt``; the
   model sees both ends and the path.
2. **Storage failure keeps the original.** A write that fails must not cost the
   content -- the plain truncation below is the fallback, never a reason to drop
   it.
3. **A notice longer than the thing it replaces is worse than nothing.** If the
   preview plus its notice would not fit the budget, the original stays as-is.

Tools that already bound their own output (``read``, ``bash``) belong in
``skip``: their result ends a few lines past the limit only because of their own
continuation notice, and re-cutting it would eat that notice.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from runtime.fs.workspace import Workspace
from tools.truncate import DEFAULT_MAX_BYTES, DEFAULT_MAX_LINES, truncate
from contracts.chat import ToolCallBlock, ToolResultBlock
from contracts.errors import ToolError
from plugins.tools.tool_hook import ToolHook

__all__ = ["RetainResults"]


_NOTICE = (
    "\n\n(Omitted {omitted} bytes. Full result stored at {path}. "
    "Use read with offset/limit, or grep this path to search within it.)"
)

_SEPARATOR = "\n\n[...]\n\n"

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _file_name(call_id: str) -> str:
    """A call id made safe for a path.

    The id comes from the model, so it may contain ``/`` or ``..``. Stripping
    everything else keeps a spill file inside the spill directory.
    """
    cleaned = _UNSAFE.sub("_", call_id).strip("._")
    return cleaned[:64] or "result"


class RetainResults(ToolHook):
    """Spill oversized results to a file, or truncate when spilling is not possible.

    Pass ``workspace`` to enable spilling; without one this degrades to plain
    truncation, which is also what happens when the write is refused (a
    ``read-only`` sandbox, a full disk).
    """

    def __init__(
        self,
        *,
        workspace: Workspace | None = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_lines: int = DEFAULT_MAX_LINES,
        skip: Iterable[str] = (),
    ) -> None:
        self._workspace = workspace
        self._max_bytes = max_bytes
        self._max_lines = max_lines
        self._skip = frozenset(skip)

    def applies_to(self, tool_name: str) -> bool:
        return tool_name not in self._skip

    def after(self, call: ToolCallBlock, result: ToolResultBlock) -> ToolResultBlock:
        data = result.content.encode("utf-8")
        if len(data) <= self._max_bytes:
            return result

        if self._workspace is not None:
            spilled = self._spill(call, result, data)
            if spilled is not None:
                return spilled

        return self._truncate(result)

    # -- internals --------------------------------------------------------- #

    def _spill(
        self,
        call: ToolCallBlock,
        result: ToolResultBlock,
        data: bytes,
    ) -> ToolResultBlock | None:
        """Write the full result and return the preview, or ``None`` to fall back."""
        assert self._workspace is not None
        relative = f"{self._workspace.config.state_dir}/spill/{_file_name(call.id)}.txt"

        try:
            self._workspace.write_text(relative, result.content)
        except (OSError, ToolError):
            return None

        notice = _NOTICE.format(omitted=len(data), path=relative)
        separator = _SEPARATOR.encode("utf-8")
        budget = self._max_bytes - len(notice.encode("utf-8"))
        if budget <= len(separator):
            return None

        head_bytes = (budget - len(separator)) // 2
        tail_bytes = budget - len(separator) - head_bytes
        head = data[:head_bytes].decode("utf-8", errors="replace")
        tail = data[-tail_bytes:].decode("utf-8", errors="replace")

        content = f"{head}{_SEPARATOR}{tail}{notice}"
        if len(content.encode("utf-8")) > self._max_bytes:
            # Byte splitting cannot guarantee the budget; refusing to replace is
            # safer than shipping something larger than what it replaced.
            return None
        return result.model_copy(update={"content": content})

    def _truncate(self, result: ToolResultBlock) -> ToolResultBlock:
        cut = truncate(
            result.content,
            max_lines=self._max_lines,
            max_bytes=self._max_bytes,
        )
        if not cut.truncated:
            return result

        notice = (
            f"\n\n[output truncated: showing {cut.output_lines} "
            f"of {cut.total_lines} lines]"
        )
        return result.model_copy(update={"content": cut.content + notice})
