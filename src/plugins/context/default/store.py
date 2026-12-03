"""Keeping oversized tool output out of the conversation.

A tool can return more text than is worth re-sending on every later request. The
answer is not to drop it -- the model may still need it -- but to write it to disk
once and leave a short pointer in its place.

Three rules, and both callers depend on all of them:

* **Stored text is never lost.** If the file cannot be written, the text comes back
  unchanged. A conversation that overflows is a smaller problem than tool output
  that silently vanished.
* **One call id, one file.** The id comes from the model, so it is made
  filesystem-safe first; a result already on disk is reused rather than written
  again under a second name.
* **The marker is parseable.** :func:`stored_path` reads the path back out of the
  text, which is how a second pass recognises work the first already did.
"""

from __future__ import annotations

import re

from contracts.errors import ToolError
from runtime.fs.workspace import Workspace

__all__ = ["DEFAULT_BUDGET", "OutputStore"]


#: Characters kept inline when a result has to be stored.
DEFAULT_BUDGET = 50_000

#: Directory under the workspace's state dir where stored output lives.
_DIRECTORY = "outputs"

#: What replaces the part that moved to disk.
_MARKER = "\n\n[... middle stored at {path} ...]\n\n"

#: A relative path may itself start with a dot (``.evateam/...``), so match to the
#: next whitespace and drop the sentence's trailing period afterwards.
_STORED = re.compile(r"stored at (?P<path>\S+)")

#: A call id may contain ``/`` or ``..``; stripping everything else keeps the file
#: inside its directory.
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


class OutputStore:
    """Moves oversized text onto disk and leaves a pointer behind."""

    def __init__(self, workspace: Workspace, *, directory: str = _DIRECTORY) -> None:
        self.workspace = workspace
        self.directory = directory

    def shorten(self, key: str, text: str, *, budget: int = DEFAULT_BUDGET) -> str:
        """Return what the model should see in place of ``text``.

        Under budget the text passes through untouched. Over budget, the whole of
        it is written under the state directory and the returned text is a head, a
        marker naming the file, and a tail.
        """
        if len(text) <= budget:
            return text

        path = stored_path(text) or self._write(key, text)
        if path is None:
            # Nowhere to put it, so nothing is taken away.
            return text

        room = max(0, budget - len(_MARKER.format(path=path)))
        head = text[: room // 2]
        tail = text[-(room - room // 2) :] if room else ""
        return f"{head}{_MARKER.format(path=path)}{tail}"

    def _write(self, key: str, text: str) -> str | None:
        """Store ``text`` and return its workspace-relative path, or ``None``."""
        relative = f"{self.workspace.config.state_dir}/{self.directory}/{_file_name(key)}.txt"
        try:
            self.workspace.write_text(relative, text)
        except (OSError, ToolError):
            # A read-only sandbox, a full disk, a refused path: all the same answer.
            return None
        return relative


def stored_path(text: str) -> str | None:
    """The file a previous store recorded, if the text carries a marker."""
    found = _STORED.search(text)
    return found.group("path").rstrip(".") if found else None


def _file_name(key: str) -> str:
    cleaned = _UNSAFE.sub("_", key).strip("._")
    return cleaned[:64] or "output"
