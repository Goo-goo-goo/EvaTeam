"""One adjustment step around a tool call.

A hook is the place to change what the model sees without touching the tool or
the executor: trim an oversized result, redact a secret, rewrite an MCP response
into the shape the model expects.

Two bounds keep it from becoming a second policy layer:

1. **A hook sees a call, not a capability.** It cannot decide whether a tool
   exists; :class:`~tools.base.ToolSet` already did. It only adjusts the result.
2. **The tool filter lives in the hook.** A hook that cares about some tools
   checks ``call.name`` itself. A dispatcher above it would have to know the same
   names, and could disagree with the policy it is delegating to.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from contracts.chat import ToolCallBlock, ToolResultBlock

__all__ = ["ToolHook"]


class ToolHook(ABC):
    """Adjusts a finished call's result before it enters the transcript."""

    @property
    def name(self) -> str:
        """Label used in diagnostics. Defaults to the class name."""
        return type(self).__name__

    @abstractmethod
    def after(self, call: ToolCallBlock, result: ToolResultBlock) -> ToolResultBlock:
        """Adjust the result before the model sees it.

        ``result`` is frozen, so return a modified copy
        (``result.model_copy(update={...})``) rather than mutating it. This runs
        for error results too: a redaction hook has to cover an error message that
        quotes the very secret it is hiding.
        """
        raise NotImplementedError
