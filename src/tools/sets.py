"""Which tools a session exposes.

The set *is* the capability boundary. ``read_only`` has no ``bash`` because a
shell cannot be made read-only by choosing a different name for it, and
``coding`` has no ``grep``/``find``/``ls`` because ``bash`` already covers them.

    with bash    -> read + write + edit  (what bash does badly)
    without bash -> read + grep + find + ls  (standing in for bash)

Adding a tool means adding a builder here; a preset naming a builder that does
not exist yet fails loudly rather than silently shipping a smaller toolset.
"""

from __future__ import annotations

from collections.abc import Callable

from tools.base import Tool, ToolContext, ToolSet
from tools.bash import bash_tool
from tools.edit import edit_tool
from tools.find import find_tool
from tools.grep import grep_tool
from tools.ls import ls_tool
from tools.read import read_tool
from tools.todo import todo_tool
from tools.write import write_tool

__all__ = ["BUILDERS", "LOCAL_TOOLS", "PRESETS", "build_toolset"]


type ToolBuilder = Callable[[ToolContext], Tool]


#: Every tool that exists today. Grows as the tools are written.
BUILDERS: dict[str, ToolBuilder] = {
    "read": read_tool,
    "write": write_tool,
    "edit": edit_tool,
    "bash": bash_tool,
    "grep": grep_tool,
    "find": find_tool,
    "ls": ls_tool,
    "todo": todo_tool,
}


#: Names served by this repository's own builders. Everything else the model can
#: call -- MCP tools, plugin tools -- is foreign, and foreign tools are the ones
#: whose output nothing bounds. A hook scopes itself with it::
#:
#:     def after(self, call, result):
#:         if call.name in LOCAL_TOOLS:
#:             return result          # local tools bound their own output
#:         ...
#:
#: Deriving it from ``BUILDERS`` keeps the two from drifting.
LOCAL_TOOLS: frozenset[str] = frozenset(BUILDERS)


#: Named tool sets. Order is the order they appear in the model's prompt.
PRESETS: dict[str, tuple[str, ...]] = {
    "coding": ("read", "write", "edit", "bash", "grep", "find", "ls", "todo"),
    "read_only": ("read", "grep", "find", "ls", "todo"),
    "basic": ("read", "write"),
}


def build_toolset(preset: str, ctx: ToolContext) -> ToolSet:
    """Build a named set, or fail with the names that are still missing."""
    try:
        names = PRESETS[preset]
    except KeyError:
        raise ValueError(
            f"unknown tool preset {preset!r}; known: {sorted(PRESETS)}"
        ) from None

    missing = [name for name in names if name not in BUILDERS]
    if missing:
        raise NotImplementedError(
            f"preset {preset!r} needs tools that do not exist yet: {missing}"
        )

    return ToolSet(BUILDERS[name](ctx) for name in names)
