"""``ls``: what is in this directory.

The cheapest way to stop the model guessing at a layout. It lists names only --
not sizes, not permissions -- because a listing is read to learn a shape, and
everything else is a second tool call away.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext

__all__ = ["ls_tool"]


_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "Directory relative to the workspace root. Defaults to '.'.",
        }
    },
}


def ls_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(path: str = ".") -> str:
        try:
            names = workspace.list_dir(path)
        except NotADirectoryError as exc:
            raise ToolError(str(exc)) from exc
        except FileNotFoundError as exc:
            raise ToolError(str(exc)) from exc

        if not names:
            return f"{path}: empty"
        return "\n".join(names)

    return Tool(
        spec=ToolSpec(
            name="ls",
            description=(
                "List one directory. Directories end with '/'. Hidden and "
                "ignored entries are omitted. Prefer this over `bash ls`."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
