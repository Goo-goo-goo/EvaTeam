"""``read``: file contents, bounded and resumable.

The whole point of this tool over ``cat`` is the bound: it returns at most
2000 lines or 50KB and tells the model how to continue. A ``cat`` that returns
a 200MB log does not fail loudly -- it floods the context and the session is
over.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext
from tools.truncate import DEFAULT_MAX_BYTES, DEFAULT_MAX_LINES, format_size, truncate

__all__ = ["read_tool"]


_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File to read, relative to the workspace root.",
        },
        "offset": {
            "type": "integer",
            "description": "1-indexed line to start reading from.",
        },
        "limit": {
            "type": "integer",
            "description": "Maximum number of lines to read.",
        },
    },
    "required": ["path"],
}


def read_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(
        path: str,
        offset: int | None = None,
        limit: int | None = None,
    ) -> str:
        text = workspace.read_text(path)
        lines = text.split("\n")
        total = len(lines)

        start = max(0, (offset or 1) - 1)
        if start >= total:
            raise ToolError(
                f"offset {offset} is past the end of {path} ({total} lines)"
            )

        selected = lines[start : start + limit] if limit is not None else lines[start:]
        cut = truncate("\n".join(selected))
        end = start + cut.output_lines

        if cut.truncated and not cut.content:
            size = format_size(len(lines[start].encode("utf-8")))
            limit_size = format_size(DEFAULT_MAX_BYTES)
            return (
                f"[Line {start + 1} is {size}, over the {limit_size} limit. "
                f"Use bash: sed -n '{start + 1}p' {path} | head -c {DEFAULT_MAX_BYTES}]"
            )

        out = cut.content
        if end < total:
            out += (
                f"\n\n[Showing lines {start + 1}-{end} of {total}. "
                f"Use offset={end + 1} to continue.]"
            )
        return out

    return Tool(
        spec=ToolSpec(
            name="read",
            description=(
                f"Read a file, bounded to {DEFAULT_MAX_LINES} lines or "
                f"{format_size(DEFAULT_MAX_BYTES)}. Returns the head and says how "
                "to continue with offset/limit. Prefer this over cat or sed."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
