"""One append-only log per session, kept inside the workspace.

A conversation is not a document that gets rewritten; it is a sequence of things
that happened. Storing it as such buys three properties for free:

* **Cost.** Appending one line is O(1). Re-serialising the whole session every
  round would be O(n²) over a long conversation.
* **Crash safety.** A write that fails leaves the previous lines intact, and a
  half-written final line is discarded on the next read instead of corrupting the
  history before it.
* **Auditability.** The file is plain JSONL. Anything can read it, including the
  model, when someone needs to know what actually happened.

The log lives under ``<workspace>/.evateam/sessions/`` -- sessions follow the
workspace they belong to. Deleting the project deletes its conversations, which
is the trade that choice makes.

Two event kinds carry conversation content:

* ``message`` -- a user turn entering the transcript;
* ``round``  -- one provider call and the tool results it produced.

Compaction can rewrite history, which append-only cannot express. That is what
``checkpoint`` is for: after a compaction, the whole current transcript is
written as one event, and replay starts from the last one.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from contracts.chat import Message
from runtime.config import RuntimeConfig
from runtime.fs.workspace import Workspace
from runtime.session import Round, Session

__all__ = ["SessionLog", "SessionStore"]

#: Bumped when the line format changes incompatibly. Readers refuse what they do
#: not recognise rather than guessing at it.
FORMAT = 1

_DIRECTORY = "sessions"

#: Validates one stored message back into its variant.
_MESSAGES = TypeAdapter(Message)


class SessionLog:
    """The append-only file for one session."""

    def __init__(self, path: Path) -> None:
        self.path = path

    # -- writing ------------------------------------------------------------ #

    def append(self, event: dict[str, Any]) -> None:
        """Write one event and flush it to disk.

        The fsync is what makes a crash survivable: without it, a line can be in
        the operating system's cache when the process dies, and the file would end
        mid-record.
        """
        line = json.dumps({"v": FORMAT, **event}, ensure_ascii=False) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def message(self, message: Message) -> None:
        self.append({"type": "message", "message": message.model_dump(mode="json")})

    def round(self, round_: Round) -> None:
        self.append({"type": "round", **round_.to_record()})

    def context(self, tokens: int, budget: int | None) -> None:
        """Record the meter's view after a round.

        The transcript alone cannot be priced exactly: the system prompt is
        rebuilt at load time and the provider's cache changes what was actually
        billed. This line is what a replayed UI shows, so it is the measured
        number rather than a re-estimate.
        """
        self.append({"type": "context", "tokens": tokens, "budget": budget})

    def checkpoint(self, transcript: list[Message]) -> None:
        """Record the whole current transcript, replacing earlier history."""
        self.append(
            {
                "type": "checkpoint",
                "transcript": [m.model_dump(mode="json") for m in transcript],
            }
        )

    def end(self, status: str) -> None:
        self.append({"type": "end", "status": status})

    def model(self, provider: str, model: str) -> None:
        """Record which model this session answers with from now on."""
        self.append({"type": "model", "provider": provider, "model": model})

    def selected_model(self) -> tuple[str, str] | None:
        """The last model the session was pointed at, if it ever was."""
        chosen: tuple[str, str] | None = None
        for event in self.events():
            if event.get("type") != "model":
                continue
            provider = event.get("provider")
            model = event.get("model")
            if isinstance(provider, str) and isinstance(model, str):
                chosen = (provider, model)
        return chosen

    def archive(self) -> None:
        """Move the session out of the list, without touching the transcript."""
        self.append({"type": "archive"})

    def unarchive(self) -> None:
        self.append({"type": "unarchive"})

    def archived(self) -> bool:
        """Whether the last archive event says this session is archived.

        The last one wins, so archive/unarchive pairs are a toggle rather than a
        state the writer has to keep consistent.
        """
        state = False
        for event in self.events():
            if event.get("type") == "archive":
                state = True
            elif event.get("type") == "unarchive":
                state = False
        return state

    # -- reading ------------------------------------------------------------ #

    def events(self) -> Iterator[dict[str, Any]]:
        """Every readable event, in order.

        A file that ends mid-line was interrupted while appending; that partial
        line is skipped. A record the reader does not understand stops replay and
        is reported, never silently dropped -- losing history quietly is worse
        than failing loudly.
        """
        if not self.path.exists():
            return

        with self.path.open("r", encoding="utf-8") as handle:
            for number, line in enumerate(handle, start=1):
                if not line.endswith("\n"):
                    break  # torn tail: interrupted mid-write
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    break
                if event.get("v") != FORMAT:
                    raise ValueError(
                        f"{self.path}:{number}: unknown log version {event.get('v')!r}"
                    )
                yield event

    def transcript(self) -> list[Message]:
        """Rebuild the conversation: the last checkpoint plus what came after."""
        messages: list[Message] = []
        for event in self.events():
            kind = event.get("type")
            if kind == "checkpoint":
                messages = [_load(m) for m in event["transcript"]]
            elif kind == "message":
                messages.append(_load(event["message"]))
            elif kind == "round":
                messages.extend(_load(m) for m in event["messages"])
        return messages

    def header(self) -> dict[str, Any] | None:
        for event in self.events():
            if event.get("type") == "header":
                return event
        return None


class SessionStore:
    """One log per session, under the workspace's state directory."""

    def __init__(self, workspace: Workspace, *, directory: str = _DIRECTORY) -> None:
        self.workspace = workspace
        self.directory = directory

    @property
    def root(self) -> Path:
        return self.workspace.config.state_path / self.directory

    def path(self, session_id: str) -> Path:
        return self.root / f"{_safe(session_id)}.jsonl"

    def log(self, session_id: str) -> SessionLog:
        return SessionLog(self.path(session_id))

    def start(self, session: Session, *, runtime: RuntimeConfig | None = None) -> SessionLog:
        """Open the log for ``session``, writing its header if it is new.

        The transcript is deliberately not written here: it is the log itself, and
        copying it in would duplicate every message.

        ``runtime`` is recorded so a later reader can tell which model and tools
        produced the conversation. Credentials survive only as ``**********`` --
        ``ProviderConfig`` refuses to serialize its key -- which means a resumed
        session needs the key supplied again rather than read back.
        """
        log = self.log(session.session_id)
        if log.header() is None:
            log.append(
                {
                    "type": "header",
                    "session_id": session.session_id,
                    "created_at": _stamp(session.created_at),
                    "workspace": self.workspace.config.model_dump(mode="json"),
                    "sandbox": self.workspace.policy.model_dump(mode="json"),
                    "runtime": None if runtime is None else runtime.model_dump(mode="json"),
                }
            )
        return log

    def load(self, session_id: str) -> Session:
        """Rebuild a session from its log.

        The transcript comes from replaying the log; ``status`` from the last
        ``end`` event, so a conversation that finished failed stays failed on
        the next open. Credentials are not recoverable -- the header holds them
        as ``**********`` -- so a resumed session needs its key supplied again
        before it can call a provider.
        """
        log = self.log(session_id)
        header = log.header()
        if header is None:
            raise LookupError(f"no session {session_id!r} under {self.root}")

        status = "idle"
        for event in log.events():
            if event.get("type") == "end":
                status = event["status"]

        return Session(
            session_id=header["session_id"],
            created_at=datetime.fromisoformat(header["created_at"]),
            updated_at=datetime.fromtimestamp(log.path.stat().st_mtime, tz=UTC),
            status=status,
            transcript=log.transcript(),
        )

    def sessions(self) -> list[str]:
        """Ids of every session stored for this workspace."""
        if not self.root.exists():
            return []
        return sorted(path.stem for path in self.root.glob("*.jsonl"))


# -- helpers ---------------------------------------------------------------- #


def _load(raw: dict[str, Any]) -> Message:
    """Rebuild one message from its stored form."""
    return _MESSAGES.validate_python(raw)


def _safe(session_id: str) -> str:
    """A session id as a single path segment: no separators, no traversal."""
    cleaned = "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)
    return cleaned[:96] or "session"


def _stamp(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()
