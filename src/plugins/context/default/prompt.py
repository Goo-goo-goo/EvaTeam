"""What the model is told before the first request.

Split from the rest of the context manager because it runs exactly once and
depends on nothing the loop produces: a template, the tool list, and three facts
about the workspace.
"""

from __future__ import annotations

from collections.abc import Sequence

from contracts.chat import Message, SystemMessage, ToolSpec
from plugins.context.default.environment import describe
from runtime.fs.workspace import Workspace

__all__ = ["DEFAULT_SYS_TEMPLATE", "PromptBuilder"]


#: The stable half of the system prompt.
#:
#: Kept free of anything that changes between requests -- times, sandbox mode,
#: file listings -- because the system prompt is the part providers cache. A value
#: that moves would invalidate that cache on every turn.
#:
#: Per-tool usage notes live on each ``ToolSpec`` and reach the model through
#: ``tools=``; only rules spanning several tools belong here, or the same sentence
#: is paid for twice.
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


class PromptBuilder:
    """Assembles the system message that opens a conversation."""

    def __init__(
        self,
        workspace: Workspace,
        *,
        tools: Sequence[ToolSpec] = (),
        user_prompt: str | None = None,
        template: str = DEFAULT_SYS_TEMPLATE,
    ) -> None:
        self.workspace = workspace
        self.tools = list(tools)
        self.user_prompt = user_prompt
        self.template = template

    def build(self, transcript: list[Message]) -> list[Message]:
        """Put the system message in front of an empty transcript.

        A transcript that already has content came from storage, so it keeps the
        prompt it was created with; rebuilding it would silently change a
        conversation that is already in progress.
        """
        if transcript:
            return transcript

        parts = [
            self.template,
            self.user_prompt,
            f"## Environment\n\n{describe(self.workspace.root, self.workspace.policy)}",
            self._tool_section(),
        ]
        text = "\n\n".join(part.strip() for part in parts if part and part.strip())
        return [SystemMessage.from_text(text)]

    def _tool_section(self) -> str:
        """One bullet per tool, using the first sentence of its description."""
        if not self.tools:
            return ""
        lines = []
        for tool in self.tools:
            first = tool.description.split("\n", 1)[0]
            lines.append(f"- {tool.name}: {first.split('. ', 1)[0].rstrip('.')}")
        return "## Tools Available\n\n" + "\n".join(lines)
