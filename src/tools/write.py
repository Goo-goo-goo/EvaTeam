"""``write``: replace a file's contents.

Whole-file only. Changing a few lines belongs in ``edit``, which refuses to
touch anything it did not match exactly; a whole-file write would silently
discard everything the model did not read first.

The sandbox check is not here -- it lives in ``Workspace.write_bytes``, so a
refused path never reaches the disk.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from tools.base import Tool, ToolContext

__all__ = ["write_tool"]


_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File to write, relative to the workspace root.",
        },
        "content": {
            "type": "string",
            "description": "Full contents. The file is replaced, not merged.",
        },
    },
    "required": ["path", "content"],
}


def write_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(path: str, content: str) -> str:
        workspace.write_text(path, content)
        written = len(content.encode("utf-8"))
        return f"Wrote {written} bytes to {path}"

    return Tool(
        spec=ToolSpec(
            name="write",
            description=(
                "Write a whole file, creating parent directories. Use only for "
                "new files or complete rewrites; use edit to change part of an "
                "existing file."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
