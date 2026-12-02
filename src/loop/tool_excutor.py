"""Running one round's tool calls at the same time.

The model may ask for several calls in a single turn, and they are independent by
construction: each one is answered by its own result. Running them one after
another would make a round as slow as the sum of its calls, so this executes them
concurrently and collects the answers in the order the model asked.

Three rules the rest of the loop relies on:

* **Order is preserved.** Result *i* answers call *i*, whatever finished first.
* **A failure is a result.** A tool that raises produces an ``is_error`` result,
  not an exception: the model can read what went wrong and try again. Only
  cancellation stops the whole round.
* **Handlers are synchronous** (``ToolHandler`` returns ``str``), so each one runs
  in a worker thread. Without that, ``asyncio.gather`` would still run them one at
  a time -- the coroutines would each block the event loop in turn.
"""

from __future__ import annotations

import asyncio

from contracts.chat import ToolCallBlock, ToolResultBlock
from contracts.errors import ToolError
from plugins.tools.tool_hook import ToolHook
from tools.base import ToolSet

__all__ = ["ToolExecutor"]


class ToolExecutor:
    """Executes every call of one assistant turn, concurrently."""

    def __init__(
        self,
        tools: ToolSet,
        hook: ToolHook | None = None,
    ) -> None:
        self.tools = tools
        #: Applied to every result before it is returned. One hook, not a chain:
        #: with a single implementation there is no ordering to get wrong.
        self.hook = hook

    async def execute(self, calls: list[ToolCallBlock]) -> list[ToolResultBlock]:
        """Run ``calls`` together and return one result per call, in order."""
        if not calls:
            return []

        tasks = [asyncio.create_task(self._run_one(call)) for call in calls]
        try:
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        except asyncio.CancelledError:
            # Nothing the tools do is interruptible, but the round is over: do
            # not leave work running behind a cancelled turn.
            for task in tasks:
                task.cancel()
            raise

        return [
            outcome
            if isinstance(outcome, ToolResultBlock)
            else ToolResultBlock(
                tool_call_id=call.id, content=_explain(outcome), is_error=True
            )
            for call, outcome in zip(calls, outcomes)
        ]

    async def _run_one(self, call: ToolCallBlock) -> ToolResultBlock:
        """One call: hooks in, handler, hooks out."""
        tool = self.tools.get(call.name)
        if tool is None:
            raise ToolError(f"unknown tool: {call.name}")

        output = await asyncio.to_thread(lambda: tool.handler(**call.arguments))
        result = ToolResultBlock(tool_call_id=call.id, content=str(output))

        if self.hook is not None:
            result = self.hook.after(call, result)
        return result


def _explain(error: BaseException) -> str:
    """The text a failed call hands back to the model.

    ``ToolError`` messages are written for a reader and pass through unchanged;
    anything else is labelled, because an unexpected crash must not look like a
    normal result the model can reason about.
    """
    if isinstance(error, ToolError):
        return str(error)
    return f"{type(error).__name__}: {error}"
