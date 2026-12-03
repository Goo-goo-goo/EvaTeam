"""The host filesystem, reached through :class:`~.workspace.Workspace`.

Every method is implemented here, so this file is the complete description of how
a local workspace behaves -- including the sandbox check in
:meth:`LocalWorkspace.write_text`, which no base class can enforce for us.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import override

from contracts.errors import ToolError
from runtime.sandbox import SandboxPolicy, canonicalize, check_mutation
from runtime.fs.config import WorkspaceConfig
from runtime.fs.workspace import DEFAULT_GLOB_LIMIT, Workspace

__all__ = ["LocalWorkspace"]


class LocalWorkspace(Workspace):
    """A workspace on the machine running the agent."""

    def __init__(
        self,
        config: WorkspaceConfig,
        *,
        policy: SandboxPolicy | None = None,
    ) -> None:
        root = canonicalize(config.root)
        resolved = policy or SandboxPolicy(root=root)

        if canonicalize(resolved.root) != root:
            raise ValueError(
                "sandbox root must match the workspace root: "
                f"{canonicalize(resolved.root)} != {root}"
            )
        if not root.is_dir():
            raise ValueError(f"workspace root is not a directory: {root}")

        self.config = config.model_copy(update={"root": root})
        self.root = root
        self.policy = resolved

    def __repr__(self) -> str:
        return f"LocalWorkspace(root={str(self.root)!r}, mode={self.policy.mode!r})"

    # -- paths ------------------------------------------------------------- #

    @override
    def resolve(self, raw: str) -> Path:
        path = Path(raw).expanduser()
        return (path if path.is_absolute() else self.root / path).resolve()

    @override
    def display(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return str(path)

    @override
    def is_ignored(self, path: Path) -> bool:
        return self.config.is_ignored(path)

    # -- reads ------------------------------------------------------------- #

    @override
    def read_text(self, raw: str) -> str:
        path = self.resolve(raw)
        try:
            size = path.stat().st_size
        except (FileNotFoundError, NotADirectoryError) as exc:
            raise FileNotFoundError(f"no such file: {self.display(path)}") from exc

        limit = self.config.max_read_bytes
        if size > limit:
            raise ToolError(
                f"{self.display(path)} is {size} bytes, over the {limit} byte "
                "read limit; use offset/limit or bash to read part of it"
            )
        return path.read_bytes().decode(self.config.encoding)

    @override
    def list_dir(self, raw: str) -> list[str]:
        path = self.resolve(raw)
        if not path.is_dir():
            raise NotADirectoryError(f"not a directory: {self.display(path)}")

        names: list[str] = []
        for entry in path.iterdir():
            if self.is_ignored(entry):
                continue
            names.append(f"{entry.name}/" if entry.is_dir() else entry.name)
        return sorted(names)

    @override
    def glob(self, pattern: str, *, limit: int = DEFAULT_GLOB_LIMIT) -> list[Path]:
        matches: list[Path] = []
        for path in self._walk(self.root):
            if path.relative_to(self.root).full_match(pattern):
                matches.append(path)
                if len(matches) > limit:
                    raise ToolError(
                        f"more than {limit} paths match {pattern!r}; "
                        "narrow the pattern"
                    )
        return sorted(matches)

    def _walk(self, directory: Path) -> Iterator[Path]:
        """Visible entries below ``directory``, pruning ignored subtrees.

        Pruning is what makes ``**`` affordable on a repository with a full
        ``node_modules``. Symlinked directories are not followed -- a link to
        ``/etc`` would otherwise let a workspace-relative pattern list the host.
        """
        for entry in directory.iterdir():
            if self.is_ignored(entry):
                continue
            yield entry
            if entry.is_dir() and not entry.is_symlink():
                yield from self._walk(entry)

    # -- writes ------------------------------------------------------------ #

    @override
    def write_text(self, raw: str, text: str) -> None:
        path = self.resolve(raw)
        check_mutation(path, self.policy)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode(self.config.encoding))
