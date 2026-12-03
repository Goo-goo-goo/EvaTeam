"""Workspace description: where a session works and what its tools may look at.

Pure data. Constructing a :class:`WorkspaceConfig` touches no disk: whether the
root exists, is a directory, or is reachable through a symlink is the runtime
``Workspace`` object's problem. Keeping the split means the same config can be
built in a test, shipped in a project file and edited by a UI without any of
those creating directories as a side effect.

What lives where:

* here -- the root, what tools may *see* (``ignore``), encoding, read limits;
* :mod:`security` -- what tools may *write* (the sandbox policy);
* ``workspace`` -- the code that resolves paths and touches the disk.

An ignored path is **hidden, not forbidden**. Access control belongs to the
sandbox; ``ignore`` only keeps generated noise out of listings and searches.
Reading an ignored file is still allowed -- do not turn this into a permission
check, or the two will drift apart and disagree.
"""

from __future__ import annotations

import codecs
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = ["DEFAULT_IGNORE", "WorkspaceConfig"]


#: Paths tools should not see: version control, dependency trees, build output
#: and the runtime's own state directory.
DEFAULT_IGNORE: tuple[str, ...] = (
    ".git",
    ".hg",
    ".svn",
    ".evateam",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "dist",
    "build",
    "out",
    "target",
)


class WorkspaceConfig(BaseModel):
    """Where the session works, and the limits tools operate under.

    ``root`` must be absolute. A relative root would be resolved against the
    process working directory, so the same config would point somewhere else
    depending on where it was loaded -- a failure that is hard to see and easy
    to avoid. It is deliberately *not* resolved here: the written path is
    preserved, and symlinks are followed once, in ``Workspace``.

    There is no ``max_write_bytes`` on purpose. A tool call's content comes from
    the model's output, which the provider already caps; a second limit would
    only add a failure mode nobody hits.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_type: Literal["local"] = Field(
        default="local",
        description="Workspace backend; only 'local' exists today.",
    )
    root: Path = Field(description="Absolute path to the workspace root.")
    state_dir: Path = Field(
        default=Path(".evateam"),
        description=(
            "Workspace-relative directory for runtime state (logs, command "
            "output, scratch). Hidden from listings by DEFAULT_IGNORE."
        ),
    )
    ignore: list[str] = Field(
        default_factory=lambda: list(DEFAULT_IGNORE),
        description="Patterns tools should not see, matched by name and path part.",
    )
    encoding: str = Field(
        default="utf-8", description="Text encoding used for reads and writes."
    )
    max_read_bytes: int = Field(
        default=1_000_000,
        gt=0,
        description="Largest single file a tool may read, in bytes.",
    )

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.root.is_absolute():
            raise ValueError(f"root must be absolute, got {self.root!r}")

        if not self.state_dir.parts:
            raise ValueError("state_dir cannot be empty or '.'")
        if self.state_dir.is_absolute() or ".." in self.state_dir.parts:
            raise ValueError(
                f"state_dir must stay inside the root, got {self.state_dir!r}"
            )

        try:
            codecs.lookup(self.encoding)
        except LookupError as exc:
            raise ValueError(f"unknown encoding {self.encoding!r}") from exc

        return self

    @property
    def state_path(self) -> Path:
        """Where runtime state belongs. Nothing is created here."""
        return self.root / self.state_dir

    def is_ignored(self, path: Path) -> bool:
        """Whether tools should hide ``path``.

        A path matches when its workspace-relative posix form, its file name,
        or **any parent directory name** matches a pattern -- so one
        ``node_modules`` entry covers every depth without ``**/node_modules/**``.

        ``path`` should already be resolved and inside ``root``; a path that
        cannot be made relative is matched on its own parts instead, which keeps
        the answer sensible rather than raising during a listing.
        """
        try:
            parts = path.relative_to(self.root).parts
        except ValueError:
            parts = path.parts

        if not parts:
            return False

        candidates = {Path(*parts).as_posix(), *parts}
        return any(
            fnmatchcase(candidate, pattern)
            for candidate in candidates
            for pattern in self.ignore
        )
