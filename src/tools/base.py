"""The tool contract: what the model can call, and what a tool needs to run.

A tool is a :class:`~src.contracts.chat.ToolSpec` (what the model sees) bound to a
handler (what actually runs). Dependencies are closed over when the tool is
built, not passed at call time, so a handler's signature matches its dec lared
parameters exactly -- no hidden ``workspace`` argument to leak into the schema.

Tools sit above the capability packages and below the loop::

    loop ──► tools ──► runtime.fs    (files)
                   └─► runtime.shell (processes)
                   └─► runtime.sandbox (shared policy)

A tool never reaches for a database, a session or a config file. If one needs
something beyond a workspace and a runner, the dependency belongs in
:class:`ToolContext`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from runtime.fs.workspace import Workspace
from runtime.shell.runner import CommandRunner
from contracts.chat import ToolSpec

__all__ = ["Tool", "ToolContext", "ToolHandler", "ToolSet"]


#: Runs one call. Arguments are the parsed tool-call arguments; the return value
#: becomes ``ToolResultBlock.content``. Raise ``ToolError`` to report a failure
#: the model should see and correct.
type ToolHandler = Callable[..., str]


@dataclass(frozen=True, slots=True)
class ToolContext:
    """Everything a tool may use, injected at build time.

    ``workspace`` is the interface, not ``LocalWorkspace``: a tool written
    against this runs unchanged over a container or SSH workspace.
    """

    workspace: Workspace
    runner: CommandRunner


@dataclass(frozen=True, slots=True)
class Tool:
    """One callable the model can see."""

    spec: ToolSpec
    handler: ToolHandler

    @property
    def name(self) -> str:
        return self.spec.name


class ToolSet:
    """The tools one session exposes, in declaration order.

    The set *is* the capability boundary: a tool that is not here is not in the
    model's prompt, so it cannot be called. There is no per-call permission
    check above this -- narrowing what the agent can do means narrowing the set.
    """

    def __init__(self, tools: Iterable[Tool]) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError(f"duplicate tool name: {tool.name!r}")
            self._tools[tool.name] = tool

    def specs(self) -> list[ToolSpec]:
        """Declarations to send to the provider, in build order."""
        return [tool.spec for tool in self._tools.values()]

    def get(self, name: str) -> Tool | None:
        """The tool, or ``None`` when the model named something it cannot see."""
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __iter__(self) -> Iterator[Tool]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)
