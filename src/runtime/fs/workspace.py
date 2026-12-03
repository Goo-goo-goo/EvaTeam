"""The workspace contract: one door to a filesystem, wherever it lives.

A workspace is a *place to work*: a root, an encoding, an ignore list, a read
limit, and a sandbox policy. :class:`~.local.LocalWorkspace` serves the host
filesystem; a container or SSH workspace would serve a remote one. Tools talk to
the methods here and never to ``pathlib``.

The interface carries no behaviour, deliberately. A remote workspace wants
``glob`` to be one ``find`` on the far side, not a walk costing a round trip per
directory -- so a base class that implemented anything in terms of local
primitives would be something every remote transport has to override and then
distrust.

An implementation must get these right:

* **Writes call** :func:`~src.runtime.sandbox.check_mutation` **first.** There is
  no other enforcement point for file tools.
* **Paths go through** :meth:`resolve`, so a relative path anchors at the root
  and symlinks are followed exactly once.
* **Reads are never range-checked.** Only ``max_read_bytes`` applies.
* **Ignored paths are hidden, not forbidden** -- gone from :meth:`list_dir` and
  :meth:`glob`, still readable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from runtime.sandbox import SandboxPolicy
from runtime.fs.config import WorkspaceConfig

__all__ = ["DEFAULT_GLOB_LIMIT", "Workspace"]


#: How many matches ``glob`` may return before it stops. A bare ``**/*`` under a
#: dependency tree would otherwise flood the context window.
DEFAULT_GLOB_LIMIT = 1000


class Workspace(ABC):
    """A place to work: a root plus the rules for looking at it."""

    root: Path
    config: WorkspaceConfig
    policy: SandboxPolicy

    @abstractmethod
    def resolve(self, raw: str) -> Path:
        """Turn a model-supplied path into an absolute one.

        ``~`` is expanded, a relative path anchors at the root, symlinks are
        followed. Range is *not* checked -- that is the policy's job.
        """

    @abstractmethod
    def display(self, path: Path) -> str:
        """Workspace-relative form for logs and messages; never raises."""

    @abstractmethod
    def is_ignored(self, path: Path) -> bool:
        """Whether tools should hide ``path``. Hiding is not forbidding."""

    @abstractmethod
    def read_text(self, raw: str) -> str:
        """Read a file as text, refusing anything over ``max_read_bytes``.

        A decode failure must raise rather than substitute replacement
        characters: the model may write back what it read.
        """

    @abstractmethod
    def write_text(self, raw: str, text: str) -> None:
        """Write a file after ``check_mutation`` allowed it, creating parents."""

    @abstractmethod
    def list_dir(self, raw: str) -> list[str]:
        """Names in one directory, directories suffixed with ``/``.

        Ignored entries are filtered out.
        """

    @abstractmethod
    def glob(self, pattern: str, *, limit: int = DEFAULT_GLOB_LIMIT) -> list[Path]:
        """Paths under the root matching ``pattern``, ignored entries removed."""
