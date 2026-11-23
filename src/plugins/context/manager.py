"""The context stage contract.

Every stage takes the session's current transcript and returns the transcript the
session should hold next. The loop writes the return value back, so a stage that
changes nothing simply returns its input -- that is the common case, and it is
what makes a no-op implementation cheap to write.

Stages run at fixed points:

==========================  ==============================================
``bootstrap``               once, when the session is first opened
``ingestBatch``             after a round's messages are appended
``afterTurn``               after the round completes -- compaction here
``prepareSubagentSpawn``    before a child session starts
``onSubagentEnded``         after a child session finishes
``dispose``                 when the engine shuts down, not per session
==========================  ==============================================

Why stages return a list instead of editing in place: a ``Message`` object is
shared with any :class:`~src.session.Round` that snapshotted the transcript, so
editing one in place rewrites that round's history as well. Returning a new list
keeps the snapshot intact.

Compaction belongs in ``afterTurn``, not before the model call, because that is
the only point where the whole round -- assistant turn and tool results -- is
already in the transcript.
"""

from __future__ import annotations

from typing import Protocol

from ...types.chat import Message

__all__ = ["ContextManager"]


class ContextManager(Protocol):
    """Hooks into the conversation's life, each returning the next transcript."""

    def bootstrap(
        self, transcript: list[Message]
    ) -> list[Message]:
        """The session has just been opened, possibly restored from storage."""

    def ingestBatch(
        self, transcript: list[Message]
    ) -> list[Message]:
        """A finished round's messages have been appended."""

    def afterTurn(
        self, transcript: list[Message]
    ) -> list[Message]:
        """The round is over. Return what the next round should start from."""

    def prepareSubagentSpawn(
        self, transcript: list[Message]
    ) -> list[Message]:
        """A child session is about to start; return its initial transcript."""

    def onSubagentEnded(
        self, transcript: list[Message]
    ) -> list[Message]:
        """A child session finished; return the parent's transcript."""

    def dispose(self, transcript: list[Message]) -> list[Message]:
        """The engine is shutting down. Return the transcript for persistence.

        Takes no ``params``: by this point there is no round in flight, only the
        final state to hand back.
        """
