"""The default context manager: the opening prompt, and one call into compaction.

Two methods, two moments. ``bootstrap`` builds the system message once;
``afterTurn`` hands the transcript to :func:`~.compression.compact`, which owns
the whole strategy. Nothing about sizing, pruning or summarising lives here.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import override

from contracts.chat import (
    ContentBlock,
    Message,
    SystemMessage,
    TextBlock,
    ToolSpec,
    UserMessage,
)
from plugins.context.default_manager.compression_proxy.compression import (
    CompressionConfig,
    Summarizer,
    compact,
)
from plugins.context.default_manager.compression_proxy.collapse import merge_same_role
from plugins.context.default_manager.compression_proxy.images import offload_images
from plugins.context.default_manager.environment import describe, runtime_line
from plugins.context.default_manager.instructions import (
    already_present,
    load_instructions,
    wrap,
)
from runtime.fs.workspace import Workspace
from runtime.sandbox import SandboxPolicy

from ..manager import ContextManager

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


class DefaultContextManager(ContextManager):
    """The strategy, configured once and reused for the session's whole life.

    Everything the stages need is given here rather than passed per call: the
    workspace (whose root and sandbox policy the prompt describes, and where
    pruned results are spilled) and the compaction settings. A caller that wants
    different behaviour supplies a different manager, not a different argument.
    """

    def __init__(
        self,
        workspace: Workspace,
        *,
        compression: CompressionConfig | None = None,
        budget_tokens: int | None = None,
        user_system_prompt: str | None = None,
        available_tools: list[ToolSpec] | None = None,
    ) -> None:
        self.workspace = workspace
        self.compression = compression or CompressionConfig()
        #: The model's input window. ``None`` disables compaction entirely, which
        #: is what a caller that has not chosen a model yet should get.
        self.budget_tokens = budget_tokens
        self.user_system_prompt = user_system_prompt
        self.available_tools = list(available_tools or ())

    @override
    def bootstrap(self, transcript: list[Message]) -> list[Message]:
        """Put the system message in front of an empty transcript.

        A transcript that already has content came from storage, so it keeps
        whatever prompt it was created with; rebuilding it would silently change
        a conversation that is already in progress.
        """
        if transcript:
            return transcript

        parts = [
            DEFAULT_SYS_TEMPLATE,
            self.user_system_prompt,
            f"## Environment\n\n{describe(self.workspace.root, self.workspace.policy)}",
        ]
        if self.available_tools:
            lines = []
            for tool in self.available_tools:
                first = tool.description.split("\n", 1)[0]
                summary = first.split(". ", 1)[0].rstrip(".")
                lines.append(f"- {tool.name}: {summary}")
            parts.append("## Tools Available\n\n" + "\n".join(lines))

        text = "\n\n".join(part.strip() for part in parts if part and part.strip())
        return [SystemMessage.from_text(text)]

    @override
    def ingestBatch(
        self,
        transcript: list[Message],
        content: list[ContentBlock],
        timestamp: bool = False,
    ) -> list[Message]:
        """Append what the user sent this turn, as one message.

        "Batch" is the several pieces of one send -- text, an image, a file
        reference -- collapsed into a single ``UserMessage``. Providers bracket a
        turn by its role, so three consecutive user messages and one user message
        with three blocks mean the same thing to the model, but only the second
        keeps the transcript shaped like the exchange that actually happened.

        Everything user-role enters here, which is what lets the transcript keep
        alternating: the workspace instructions on the first call, and whatever
        the caller sends afterwards, are folded into the message already at the
        end rather than stacked behind it.

        Returns a new list rather than extending in place: anything holding the
        previous transcript keeps seeing what it held.
        """
        blocks: list[ContentBlock] = []

        if not already_present(transcript):
            instructions = load_instructions(self.workspace)
            if instructions:
                blocks.append(TextBlock(text=wrap(instructions)))

        blocks.extend(content)
        if timestamp:
            blocks.append(TextBlock(text=f"\n{runtime_line(self.workspace.root)}"))

        if not blocks:
            return transcript
        return merge_same_role([*transcript, UserMessage(content=blocks)])

    def afterTurn(
        self,
        transcript: list[Message],
        *,
        summarize: Summarizer | None = None,
        measure: Callable[[list[Message]], int] | None = None,
    ) -> list[Message]:
        """Return the transcript the next round should start from.

        A pass-through with a name the lifecycle can bind to: the strategy is
        :func:`~.compression.compact`'s, and this module deliberately knows none
        of it.
        """
        if not self.budget_tokens:
            return transcript

        return compact(
            transcript,
            budget_tokens=self.budget_tokens,
            config=self.compression,
            summarize=summarize,
            workspace=self.workspace,
            measure=measure,
            offload=offload_images,
        )
