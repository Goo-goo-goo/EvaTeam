"""``edit``: a surgical change to an existing file.

The model names what it expects to find and what should replace it. If the old
text is missing, or appears more than once, nothing is written -- a silent
"closest match" edit is how a careful change becomes an accidental one.

``write`` exists for the other case: a whole file, new or fully rewritten.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext

__all__ = ["edit_tool"]


_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File to change, relative to the workspace root.",
        },
        "old": {
            "type": "string",
            "description": (
                "Exact text to replace, including indentation. Must appear "
                "exactly once; add surrounding lines until it is unique."
            ),
        },
        "new": {
            "type": "string",
            "description": "Text that takes its place. Empty deletes it.",
        },
    },
    "required": ["path", "old", "new"],
}


def edit_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(path: str, old: str, new: str) -> str:
        content = workspace.read_text(path)

        found = content.count(old)
        if found == 0:
            raise ToolError(
                f"{old!r} does not appear in {path}. Read the file and match the "
                "text exactly, including indentation."
            )
        if found > 1:
            raise ToolError(
                f"{old!r} appears {found} times in {path}. Include more "
                "surrounding lines so it identifies one place."
            )

        workspace.write_text(path, content.replace(old, new, 1))
        return f"Replaced 1 occurrence in {path}"

    return Tool(
        spec=ToolSpec(
            name="edit",
            description=(
                "Replace one exact occurrence of old text in an existing file. "
                "Fails when the text is missing or ambiguous. Read the file "
                "first; use write for a whole-file rewrite."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
