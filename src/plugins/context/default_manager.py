"""The default context manager: what the model knows before the first request."""

from pathlib import Path

from ...types.chat import Message, SystemMessage, ToolSpec

#: The stable half of the system prompt.
#:
#: Kept free of anything that changes between requests -- times, sandbox mode,
#: file listings -- because the system prompt is the part providers cache. A
#: value that moves would invalidate that cache on every turn.
#:
#: Per-tool usage notes live on each ``ToolSpec`` and reach the model through
#: ``tools=``; only rules spanning several tools belong here, or the same
#: sentence is paid for twice.
DEFAULT_SYS_TEMPLATE = """\
You are assistant, a coding agent working inside one workspace.

## How to work

- Look before you leap: read a file before editing it, and search the codebase
  before assuming how something works.
- Make the smallest change that solves the task. Do not refactor, rename or
  reformat code you were not asked to touch.
- When a tool reports that its output was truncated, do not guess at what was
  cut: read the rest with offset/limit, or search for the exact thing you need.
- Verify before claiming success: run the test, the type check, or the program
  itself. If you could not verify something, say so plainly.

## Answering

- Keep replies short. Say what changed and why, not a replay of every step.
- When a request is ambiguous, state the assumption you chose and continue --
  unless the ambiguity changes what you would build, in which case ask.
- When something fails, report what you actually observed: the command, the
  output, the file. Not a guess at the cause.
"""


class DefaultContextManager:
    @staticmethod
    def bootstrap(
        transcript: list[Message],
        root_path: Path,
        available_tools: list[ToolSpec],
        user_system_prompt: str | None = None,
    ) -> list[Message]:
        """Put the system message in front of an empty transcript.

        A transcript that already has content came from storage, so it keeps
        whatever prompt it was created with; rebuilding it would silently change
        a conversation that is already in progress.

        ``root`` goes into the prompt because it is stable for the life of a
        session. The sandbox *mode* does not, because it can change mid-session
        and would then leave a stale sentence behind.
        """
        if transcript:
            return transcript

        parts = [
            DEFAULT_SYS_TEMPLATE,
            user_system_prompt,
            f"## Rules\n\nWrites are allowed under: {root_path}.",
        ]
        if available_tools:
            lines = []
            for tool in available_tools:
                first = tool.description.split("\n", 1)[0]
                summary = first.split(". ", 1)[0].rstrip(".")
                lines.append(f"- {tool.name}: {summary}")
            parts.append("## Tools Available\n\n" + "\n".join(lines))

        text = "\n\n".join(part.strip() for part in parts if part and part.strip())
        return [SystemMessage.from_text(text)]
