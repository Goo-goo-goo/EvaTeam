"""Hooks that run around every tool call, local or MCP.

A hook is the one place to change *how* a call is made without touching the tool
or the loop: normalise arguments before they reach the handler, redact or trim
what comes back, record timing, rewrite an MCP result into the shape the model
expects.

Two rules keep hooks from becoming a second policy layer:

1. **A hook sees a call, not a capability.** It cannot decide whether a tool
   exists; :class:`~src.tools.base.ToolSet` already did. It can only adjust what
   is sent and what comes back.
2. **Blocking is a ``ToolError``.** There is no separate veto channel: raising is
   the same signal the loop already turns into an error result, so the model
   sees one consistent failure shape whether a tool failed or a hook refused.

Both methods are optional. A hook that only post-processes overrides
:meth:`ToolHook.after` and inherits the pass-through for :meth:`ToolHook.before`.
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Iterable, Iterator

from contracts.chat import ToolCallBlock, ToolResultBlock

__all__ = ["ToolHook", "ToolHookChain"]




class ToolHook(ABC):
    """One before/after step around a tool call.

    Subclass it, override what you need, and pass instances to
    :class:`ToolHookChain`. ``ABC`` here is a signal rather than a constraint: a
    bare ``ToolHook`` does nothing, and both methods are deliberately concrete
    so a hook can implement only one side.
    """

    @property
    def name(self) -> str:
        """Label used in diagnostics. Defaults to the class name."""
        return type(self).__name__

    def applies_to(self, tool_name: str) -> bool:
        """Whether this hook wants this tool. Defaults to every tool."""
        return True

    def before(self, call: ToolCallBlock) -> ToolCallBlock:
        """Adjust the call before it runs.

        ``call`` is frozen, so return a modified copy
        (``call.model_copy(update={"arguments": ...})``) rather than mutating it.
        Raise :class:`~src.contracts.errors.ToolError` to refuse the call; the loop
        turns it into an error result and the handler never runs.
        """
        return call

    def after(self, call: ToolCallBlock, result: ToolResultBlock) -> ToolResultBlock:
        """Adjust the result before the model sees it.

        ``result`` is frozen too. This runs for error results as well -- a
        redaction hook has to cover an error message that quotes the very secret
        it is hiding.
        """
        return result


class ToolHookChain:
    """A list of hooks applied around one call.

    ``before`` runs in list order, ``after`` in reverse: the hook that saw the
    input last sees the output first. That is what lets a hook wrap a call --
    acquire in ``before``, release in ``after`` -- instead of merely observing
    it.
    """

    def __init__(self, hooks: Iterable[ToolHook] = ()) -> None:
        self._hooks = tuple(hooks)

    def __len__(self) -> int:
        return len(self._hooks)

    def __iter__(self) -> Iterator[ToolHook]:
        return iter(self._hooks)

    def before(self, call: ToolCallBlock) -> ToolCallBlock:
        for hook in self._hooks:
            if hook.applies_to(call.name):
                call = hook.before(call)
        return call

    def after(self, call: ToolCallBlock, result: ToolResultBlock) -> ToolResultBlock:
        for hook in reversed(self._hooks):
            if hook.applies_to(call.name):
                result = hook.after(call, result)
        return result

