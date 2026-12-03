"""What enters the conversation when the user speaks.

Everything user-role passes through here, which is what lets the transcript keep
alternating: the workspace instructions on the first call, and whatever the
caller sends afterwards, are folded into the message already at the end rather
than stacked behind it.
"""

from __future__ import annotations

from contracts.chat import ContentBlock, Message, TextBlock, UserMessage
from plugins.context.default.environment import runtime_line
from plugins.context.default.instructions import injected, load_instructions, wrap
from plugins.context.default.transcript import merge_same_role
from runtime.fs.workspace import Workspace

__all__ = ["InputIntake"]


class InputIntake:
    """Turns one user send into one user message."""

    def __init__(
        self,
        workspace: Workspace,
        *,
        instructions: bool = True,
        timestamp: bool = True,
    ) -> None:
        self.workspace = workspace
        #: Whether the workspace's AGENTS.md chain joins the conversation.
        self.instructions = instructions
        #: Whether each user turn carries the clock and repository state.
        self.timestamp = timestamp
        #: The chain as last injected. Cached so the common case -- nothing
        #: changed -- costs one string compare instead of a scan of the
        #: transcript; ``None`` means "unknown", usually a resumed session, and
        #: the next call looks it up in the history instead.
        self._injected: str | None = None

    def ingest(
        self,
        transcript: list[Message],
        content: list[ContentBlock],
    ) -> list[Message]:
        """Append what the user sent, as one message.

        "Batch" is the several pieces of one send -- text, an image, a file
        reference -- collapsed into a single ``UserMessage``. Three consecutive
        user messages and one message with three blocks mean the same thing to
        the model, but only the second keeps the transcript shaped like the
        exchange that actually happened.

        Returns a new list rather than extending in place: anything holding the
        previous transcript keeps seeing what it held.
        """
        blocks: list[ContentBlock] = []
        current = self._instructions(transcript)
        if current is not None:
            blocks.append(current)

        blocks.extend(content)
        if self.timestamp:
            blocks.append(TextBlock(text=f"\n{runtime_line(self.workspace.root)}"))

        if not blocks:
            return transcript
        return merge_same_role([*transcript, UserMessage(content=blocks)])

    def _instructions(self, transcript: list[Message]) -> TextBlock | None:
        """The instruction block to send this turn, or ``None`` when not needed.

        Read every turn, sent only when it differs from what the conversation
        already carries. Re-sending an unchanged chain would repeat the same text
        in every turn; rewriting the earlier copy would invalidate the provider's
        cache from that point on. A short comparison avoids both.
        """
        if not self.instructions:
            return None

        text = load_instructions(self.workspace)
        if not text:
            return None

        known = self._injected if self._injected is not None else injected(transcript)
        self._injected = text
        if known == text:
            return None

        return TextBlock(text=wrap(text, updated=known is not None))
