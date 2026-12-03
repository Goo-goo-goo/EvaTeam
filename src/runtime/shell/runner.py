"""Running commands: the one module allowed to spawn a process.

Two responsibilities, kept apart from the policy in :mod:`security`:

* :class:`LocalRunner` runs an argv as-is;
* :class:`SeatbeltRunner` wraps the same argv in ``sandbox-exec`` so the kernel
  enforces the policy's write boundary.

Both return :class:`CommandResult` instead of raising on a non-zero exit. A
non-zero exit is normal output -- ``grep`` returns 1 when nothing matched,
``git diff --exit-code`` returns 1 when there are changes -- so turning it into
an exception would make the model retry things that already worked.

The shell is *not* chosen here. The bash tool passes ``["/bin/bash", "-lc", ...]``
and the runner wraps whatever argv it is given; keeping the shell choice in the
tool is what lets a future PowerShell tool reuse the same runners.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import override

from runtime.sandbox import SandboxPolicy

__all__ = [
    "CommandResult",
    "CommandRunner",
    "LocalRunner",
    "SeatbeltRunner",
    "build_runner",
]


#: How much combined output a run may produce before it is cut off. A runaway
#: ``yes`` or a noisy build would otherwise fill memory before the tool ever gets
#: a chance to truncate it.
DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024

_READ_CHUNK = 65536


@dataclass(frozen=True, slots=True)
class CommandResult:
    """What a finished command produced.

    ``output`` is stdout and stderr interleaved. Merging them is deliberate: the
    model reads one stream, and it avoids the deadlock that separate pipes cause
    when a child fills the stderr buffer while nobody drains it.
    """

    output: str
    exit_code: int
    timed_out: bool = False
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


class CommandRunner(ABC):
    """Anything that can run an argv under a policy."""

    @abstractmethod
    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
    ) -> CommandResult: ...


class LocalRunner(CommandRunner):
    """Runs argv directly. No confinement -- pair it with ``full-access``."""

    def __init__(self, *, max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES) -> None:
        self.max_output_bytes = max_output_bytes

    @override
    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
    ) -> CommandResult:
        proc = subprocess.Popen(
            list(argv),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=cwd,
            start_new_session=True,  # own process group, so the tree can be killed
        )
        assert proc.stdout is not None

        chunks: list[bytes] = []
        size = 0
        overflowed = False

        def pump() -> None:
            nonlocal size, overflowed
            while True:
                chunk = proc.stdout.read(_READ_CHUNK)
                if not chunk:
                    return
                if size < self.max_output_bytes:
                    room = self.max_output_bytes - size
                    kept = chunk[:room]
                    chunks.append(kept)
                    size += len(kept)
                    if len(chunk) > room:
                        overflowed = True
                else:
                    overflowed = True

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()

        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
            proc.wait()

        reader.join(timeout=5)

        return CommandResult(
            output=b"".join(chunks).decode("utf-8", errors="replace"),
            exit_code=proc.returncode,
            timed_out=timed_out,
            truncated=overflowed,
        )


def build_runner(policy: SandboxPolicy) -> CommandRunner:
    """The strongest runner this platform offers for this policy.

    A confinement layer is pointless under ``full-access`` -- the profile would
    permit everything the plain runner already does, at the cost of a subprocess
    wrapper per command. Everywhere else the kernel is asked to enforce what the
    in-process checks can only promise, because a command can write without ever
    passing through a tool.
    """
    if sys.platform == "darwin" and policy.mode != "full-access":
        return SeatbeltRunner(policy)
    return LocalRunner()


class SeatbeltRunner(CommandRunner):
    """Runs argv under macOS Seatbelt, confining writes to the policy's roots.

    Only the *write* surface is restricted; reads and network stay open, matching
    what :class:`~src.runtime.sandbox.SandboxPolicy` promises. The profile is
    intentionally permissive outside writes -- a tighter one breaks builds in
    ways that are hard to diagnose -- so treat it as a starting point to tune,
    not as an audited boundary.

    ``sandbox-exec`` is deprecated by Apple but still present and still the only
    way to confine a subprocess on macOS without a VM.
    """

    def __init__(
        self,
        policy: SandboxPolicy,
        *,
        base: LocalRunner | None = None,
        executable: str = "/usr/bin/sandbox-exec",
    ) -> None:
        if sys.platform != "darwin":
            raise RuntimeError(
                f"SeatbeltRunner needs macOS, this is {sys.platform!r}; "
                "use LocalRunner (and accept the reduced enforcement) instead"
            )
        self.policy = policy
        self.base = base if base is not None else LocalRunner()
        self.executable = executable

    @override
    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: Path | None = None,
    ) -> CommandResult:
        if not self.policy.confined:
            return self.base.run(argv, timeout=timeout, cwd=cwd)
        return self.base.run(
            [self.executable, "-p", self.profile(), *argv],
            timeout=timeout,
            cwd=cwd,
        )

    def profile(self) -> str:
        """The SBPL profile for this policy.

        Every writable root becomes one ``subpath`` rule. ``/dev/null`` is
        granted separately because shells redirect to it constantly and the
        kernel treats the device as a file write.
        """
        writes = ""
        if self.policy.mode != "read-only":
            writes = "".join(
                f'(allow file-write* (subpath "{root}"))\n'
                for root in self.policy.writable_roots()
            )

        return (
            "(version 1)\n"
            "(deny default)\n"
            "(allow process*)\n"
            "(allow signal)\n"
            "(allow sysctl-read)\n"
            "(allow mach-lookup)\n"
            "(allow file-read*)\n"
            "(allow network*)\n"
            '(allow file-write-data (literal "/dev/null"))\n'
            f"{writes}"
        )


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill the process *and its children*.

    ``proc.kill()`` alone leaves grandchildren behind -- ``npm run dev`` keeps
    the whole tree alive after the parent is gone. ``start_new_session=True``
    put the child in its own process group, so the group can be signalled at
    once. Windows has no process groups here; it falls back to the direct kill.
    """
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (AttributeError, ProcessLookupError, PermissionError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass
