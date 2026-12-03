"""Keeping one oversized tool result from filling the request.

The per-call counterpart to compaction: a single ``cat`` of a large file would
arrive whole, and every later request would pay for it until compaction noticed.
This bounds it at the moment it lands.
"""

from __future__ import annotations

from collections.abc import Iterable

from contracts.chat import ToolCallBlock, ToolResultBlock
from plugins.context.default.store import DEFAULT_BUDGET, OutputStore
from plugins.tools.tool_hook import ToolHook

__all__ = ["RetainResults"]


class RetainResults(ToolHook):
    """Stores an oversized result and leaves a pointer in its place.

    The full text goes to ``<state_dir>/outputs/``; what the model sees is a head,
    a marker naming the file, and a tail. If that file cannot be written the result
    is left whole -- see :class:`~runtime.fs.store.OutputStore`.
    """

    def __init__(
        self,
        store: OutputStore,
        *,
        budget: int = DEFAULT_BUDGET,
        skip: Iterable[str] = (),
    ) -> None:
        self._store = store
        self._budget = budget
        #: Tools whose output is already bounded by their own continuation notice.
        self._skip = frozenset(skip)

    def after(self, call: ToolCallBlock, result: ToolResultBlock) -> ToolResultBlock:
        if call.name in self._skip:
            return result

        content = self._store.shorten(call.id, result.content, budget=self._budget)
        return result if content == result.content else result.model_copy(update={"content": content})
