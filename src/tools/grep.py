"""``grep``: which lines match a pattern, and where.

Searching is how the model finds things it does not know the location of, so the
result has to be shaped for reading rather than for completeness: one line per
match, path and line number first, and a hard cap.

A file that cannot be read as text is skipped rather than reported. A binary in
the middle of a search is not a failure, it is just not a match.
"""

from __future__ import annotations

import re

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext

__all__ = ["grep_tool"]


#: Matches returned before the search stops. Enough to see the shape of a
#: result, few enough that the answer is still a hint rather than a dump.
MAX_MATCHES = 100

#: Characters kept per matching line. Minified files produce very long lines.
MAX_LINE = 300

_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {
            "type": "string",
            "description": "Python regular expression matched against each line.",
        },
        "path": {
            "type": "string",
            "description": (
                "Glob limiting which files are searched, e.g. 'src/**/*.py'. "
                "Defaults to every file in the workspace."
            ),
        },
        "ignore_case": {
            "type": "boolean",
            "description": "Case-insensitive match. Default false.",
        },
    },
    "required": ["pattern"],
}


def grep_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace

    def handler(
        pattern: str,
        path: str = "**/*",
        ignore_case: bool = False,
    ) -> str:
        try:
            expression = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as exc:
            raise ToolError(f"invalid regular expression {pattern!r}: {exc}") from exc

        try:
            candidates = workspace.glob(path)
        except ToolError as exc:
            raise exc

        hits: list[str] = []
        scanned = 0

        for candidate in candidates:
            relative = workspace.display(candidate)
            try:
                text = workspace.read_text(relative)
            except (OSError, ToolError, UnicodeDecodeError):
                # Binary, unreadable, or over the read limit: not a match.
                continue

            scanned += 1
            for number, line in enumerate(text.split("\n"), start=1):
                if not expression.search(line):
                    continue
                hits.append(f"{relative}:{number}: {_clip(line)}")
                if len(hits) >= MAX_MATCHES:
                    return "\n".join([*hits, f"\n[stopped at {MAX_MATCHES} matches]"])

        if not hits:
            return f"no match for {pattern!r} in {scanned} files"
        return "\n".join(hits)

    return Tool(
        spec=ToolSpec(
            name="grep",
            description=(
                f"Search file contents with a regular expression, returning "
                f"path:line:text. At most {MAX_MATCHES} matches. Ignored "
                "directories are skipped. Prefer this over `bash grep`."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )


def _clip(line: str) -> str:
    stripped = line.strip()
    return stripped if len(stripped) <= MAX_LINE else f"{stripped[:MAX_LINE]}…"
