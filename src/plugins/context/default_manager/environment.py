"""What the model should know about the machine it is working on.

Two flavours, split by how often they change:

* :func:`describe` -- facts that hold for the whole session: the platform, the
  workspace root, how far writes may reach. Goes into the system prompt, which
  providers cache.
* :func:`runtime_line` -- facts that move: the clock, the git branch, how many
  files are modified. Goes into the user message of each turn, never into the
  cacheable prompt.

Nothing here lists files. A directory tree is expensive, stale by the next turn,
and the model can ask for it with a tool when it actually matters.
"""

from __future__ import annotations

import datetime
import platform as platform_module
import subprocess
from pathlib import Path

from runtime.sandbox import SandboxPolicy

__all__ = ["describe", "git_state", "runtime_line"]


def describe(root: Path, policy: SandboxPolicy | None = None) -> str:
    """The session-long facts, as a block of short lines."""
    lines = [
        f"Platform: {platform_module.system().lower()}",
        f"Working directory: {root}",
    ]
    if policy is not None:
        if policy.mode == "read-only":
            lines.append("Writes: disabled (read-only session)")
        elif policy.mode == "full-access":
            lines.append("Writes: unrestricted (full access)")
        else:
            lines.append(f"Writes: allowed under {root} (workspace-write)")
    return "\n".join(lines)


def runtime_line(workspace_root: Path | None = None) -> str:
    """One bracketed line: the clock, plus repository state when there is one."""
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    parts = [f"now: {stamp}"]
    if workspace_root is not None:
        state = git_state(workspace_root)
        if state is not None:
            parts.append(state)
    return f"[{' | '.join(parts)}]"


def git_state(root: Path) -> str | None:
    """Branch and modified-file count, or ``None`` outside a git repository.

    Runs git directly rather than through the command runner: this is a read-only
    probe that must not depend on a shell being sandboxed, or on a policy that may
    have been configured to refuse execution. Any failure yields ``None`` -- not
    knowing the branch is never worth breaking a turn over.
    """
    if not (root / ".git").exists():
        return None

    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "status",
                "--porcelain=v1",
                "-b",
                "--untracked-files=normal",
            ],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if result.returncode != 0 or not result.stdout.strip():
        return None

    header, *changed = result.stdout.splitlines()
    branch = header[2:].strip().split("...")[0].strip() or "HEAD"
    count = len(changed)
    return f"git: {branch}, {count} modified" if count else f"git: {branch}, clean"
