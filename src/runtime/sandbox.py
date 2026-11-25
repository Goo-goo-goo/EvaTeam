"""Sandbox policy: what a confined capability may write.

Pure data and pure functions. This module never spawns a process and never
touches the filesystem beyond resolving paths -- the platform runners live in
``sandbox_backend``. Keeping it importable anywhere is what lets the policy be
tested without a sandbox on the host.

Two enforcement paths consume this policy, and they must share one instance:

* ``bash`` hands it to a ``CommandRunner``, which wraps the argv so the kernel
  enforces the mode;
* file tools hand it to :func:`check_mutation` before every write, which the
  process itself enforces.

The second path is weaker: a subprocess sandbox cannot cover writes made by the
agent's own process. It is the price of keeping modes switchable per session --
see ``docs/design/security.md``. Because it is weaker, the discipline is
absolute: **no tool may open a file for writing without going through here.**
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from contracts.errors import ToolError
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "PermissionDenied",
    "SandboxMode",
    "SandboxPolicy",
    "canonicalize",
    "check_move",
    "check_mutation",
]


type SandboxMode = Literal[
    "read-only",  # every write is refused
    "workspace-write",  # writes only under the workspace and granted roots
    "full-access",  # unconfined
]


class SandboxPolicy(BaseModel):
    """The file-effect policy one session runs under.

    Frozen on purpose: switching modes **replaces** the policy instead of
    mutating it, so a concurrent tool call can never observe a half-changed
    policy. The session owns the swap; everything downstream just reads.

    ``extra_writable`` exists because a linked Git worktree keeps its Git
    directory outside the workspace root: without granting it, ``git commit``
    is denied under ``workspace-write``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: SandboxMode = Field(
        default="workspace-write",
        description="File-effect mode applied to bash and file mutations alike.",
    )
    root: Path = Field(description="Absolute workspace root; the write boundary.")
    extra_writable: tuple[Path, ...] = Field(
        default=(),
        description="Absolute directories writable in addition to the root.",
    )
    allow_temp: bool = Field(
        default=True,
        description=(
            "Also allow the platform temp directory. Turn it off for the "
            "strictest configuration; add a specific path to extra_writable "
            "instead of re-enabling this."
        ),
    )

    @model_validator(mode="after")
    def _check_paths(self) -> Self:
        if not self.root.is_absolute():
            raise ValueError(f"root must be absolute, got {self.root!r}")
        for path in self.extra_writable:
            if not path.is_absolute():
                raise ValueError(
                    f"extra_writable entries must be absolute, got {path!r}"
                )
        return self

    @property
    def confined(self) -> bool:
        """Whether this policy restricts anything at all."""
        return self.mode != "full-access"

    def writable_roots(self) -> tuple[Path, ...]:
        """Directories a mutation may target under this policy.

        Canonicalized on every call. A root that is itself a symlink --
        ``/tmp`` is ``/private/tmp`` on macOS -- would otherwise never match a
        canonicalized target, and every write would be refused.

        The platform temp directory and ``/tmp`` are both included: on macOS
        ``tempfile.gettempdir()`` is a per-user path under ``/var/folders``,
        which is not the same place as ``/tmp``, and tools hardcode both.
        """
        candidates = [self.root, *self.extra_writable]
        if self.allow_temp:
            candidates.append(Path(tempfile.gettempdir()))
            candidates.append(Path("/tmp"))

        roots: list[Path] = []
        for candidate in candidates:
            real = canonicalize(candidate)
            if real not in roots:
                roots.append(real)
        return tuple(roots)




class PermissionDenied(ToolError):
    """A write the policy refused.

    Subclasses :class:`ToolError` on purpose: the loop already turns one into an
    ``is_error`` tool result, so a sandbox denial and a failing tool reach the
    model through the same path with the same shape. The message names the mode
    and the writable roots so the model can correct itself instead of retrying
    the same path.
    """

    mode: SandboxMode
    target: Path

    def __init__(
        self,
        target: Path,
        mode: SandboxMode,
        *,
        writable: tuple[Path, ...] = (),
        tool_name: str | None = None,
        tool_call_id: str | None = None,
    ) -> None:
        detail = f"[sandbox: write denied under {mode} mode] {target}"
        if writable:
            allowed = ", ".join(str(root) for root in writable)
            detail += f"; writable roots: {allowed}"
        super().__init__(detail, tool_name=tool_name, tool_call_id=tool_call_id)
        self.mode = mode
        self.target = target


def canonicalize(path: Path) -> Path:
    """Resolve symlinks and ``..`` as far as the path exists.

    Call this at check time, never reuse a path resolved earlier: between a tool
    resolving its target and the write landing, a parent directory can be
    replaced by a symlink, and the stale path would pass a check it should fail.

    ``Path.resolve`` leaves the non-existent tail alone, which is exactly what a
    write to a new file needs.
    """
    return path.expanduser().resolve()


def check_mutation(target: Path, policy: SandboxPolicy) -> None:
    """Refuse a write the policy does not allow.

    Reads are never checked: ``read-only`` forbids writes, not observation.

    Raises :class:`PermissionDenied` when the target falls outside every
    writable root, and ``ValueError`` when ``target`` is relative -- a relative
    path would be resolved against the process working directory, which is not
    the workspace boundary. ``~`` is expanded first: it names one unambiguous
    location, unlike a relative path.
    """
    if not policy.confined:
        return

    target = target.expanduser()
    if not target.is_absolute():
        raise ValueError(
            f"check_mutation needs an absolute target, got {target!r}; "
            "resolve it against the workspace first"
        )

    if policy.mode == "read-only":
        raise PermissionDenied(target, policy.mode)

    real = canonicalize(target)
    roots = policy.writable_roots()
    if not any(real.is_relative_to(root) for root in roots):
        raise PermissionDenied(target, policy.mode, writable=roots)


def check_move(source: Path, target: Path, policy: SandboxPolicy) -> None:
    """Check both ends of a move before either effect happens.

    Checking them one at a time lets a denied destination leave the source
    already deleted.
    """
    check_mutation(source, policy)
    check_mutation(target, policy)
