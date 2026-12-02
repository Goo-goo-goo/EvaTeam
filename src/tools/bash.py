"""``bash``: run a command in the workspace.

The escape hatch. Everything else is a structured tool with a schema the model
can get wrong safely; this one hands it a shell, so two things matter:

* **the same policy fences it as fences writes**, because a command can write.
  Confinement lives in the runner (Seatbelt on macOS), not in the arguments --
  there is no reliable way to decide from a string whether ``rm -rf`` is safe.
* **the output is bounded**, because a command can produce gigabytes.

A non-zero exit is a result, not an error: the model asked for the command, and
its failure is what it needs to see.
"""

from __future__ import annotations

from contracts.chat import ToolSpec
from contracts.errors import ToolError
from tools.base import Tool, ToolContext

__all__ = ["bash_tool"]


#: Commands longer than this are treated as a runaway rather than a request.
DEFAULT_TIMEOUT = 120.0

_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {
            "type": "string",
            "description": "Shell command, run with `sh -c` from the workspace root.",
        },
        "timeout": {
            "type": "number",
            "description": (
                f"Seconds before the process tree is killed. Default "
                f"{DEFAULT_TIMEOUT:g}."
            ),
        },
    },
    "required": ["command"],
}


def bash_tool(ctx: ToolContext) -> Tool:
    workspace = ctx.workspace
    runner = ctx.runner

    def handler(command: str, timeout: float | None = None) -> str:
        if not command.strip():
            raise ToolError("command is empty")

        result = runner.run(
            ["sh", "-c", command],
            cwd=workspace.root,
            timeout=timeout or DEFAULT_TIMEOUT,
        )

        parts: list[str] = []
        if result.output:
            parts.append(result.output.rstrip("\n"))
        else:
            parts.append("(no output)")

        if result.timed_out:
            parts.append(f"\n[timed out after {timeout or DEFAULT_TIMEOUT:g}s]")
        if result.truncated:
            parts.append("\n[output truncated: the command produced more than the limit]")
        if result.exit_code != 0:
            parts.append(f"\n[exit code {result.exit_code}]")

        return "\n".join(parts)

    return Tool(
        spec=ToolSpec(
            name="bash",
            description=(
                "Run a shell command from the workspace root and return its "
                "combined output. Writes stay inside the workspace sandbox; a "
                "non-zero exit is reported, not raised."
            ),
            parameters=_SCHEMA,
        ),
        handler=handler,
    )
