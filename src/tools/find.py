"""``find``: which files match a pattern.

A glob over the workspace, answered by the workspace itself -- so ignored
subtrees are pruned before they are walked, and a pattern that matches too much
fails instead of flooding the conversation.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from tools.base import Tool, ToolContext

__all__ = ["find_tool"]


_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {
            "type": "string",
            "description": (
                "Glob matched against the path relative to the workspace root, "
                "e.g. '**/*.py' or 'src/*/test_*.py'. Directories match too."
            ),
        }
    },
    "required": ["pattern"],
}


def find_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(pattern: str) -> str:
        paths = workspace.glob(pattern)
        if not paths:
            return f"no paths match {pattern!r}"
        return "\n".join(workspace.display(path) for path in paths)

    return Tool(
        spec=ToolSpec(
            name="find",
            description=(
                "List workspace paths matching a glob. Ignored directories are "
                "skipped. Prefer this over `bash find` or `ls -R`."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
