"""Loading a workspace's instruction files into the conversation.

`AGENTS.md` and `CLAUDE.md` are how a repository tells the agent how to work in
it: build commands, layout, things not to touch. The Harness loads the chain from
the workspace root down to the working directory, broad to specific, so a nested
convention overrides the one above it by being read last.

Three rules carried over from that implementation:

* **Deduplicate by content.** A `CLAUDE.md` that repeats its neighbour's text is
  a common symlink-as-copy; rendering it twice only spends tokens.
* **Drop broad before truncating specific.** When the budget is tight, the
  repository-wide file loses to the one for the directory being worked in.
* **Enter as a user message.** Instructions are durable conversation content --
  they replay, compact and get summarised like anything else the user said. They
  are not part of the cached system prompt.
"""

from __future__ import annotations

from contracts.chat import Message, TextBlock
from runtime.fs.workspace import Workspace

__all__ = [
    "DEFAULT_MAX_BYTES",
    "INSTRUCTIONS_CLOSE",
    "INSTRUCTIONS_OPEN",
    "INSTRUCTION_FILES",
    "already_present",
    "load_instructions",
    "wrap",
]


#: Markers around the block, so a later turn can tell the instructions are
#: already in the history instead of injecting them again.
INSTRUCTIONS_OPEN = "<workspace-instructions>"
INSTRUCTIONS_CLOSE = "</workspace-instructions>"


#: What counts as an instruction file. `AGENTS.md` first so it wins the
#: deduplication tie when both exist with the same text.
INSTRUCTION_FILES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md")

#: Bytes the whole chain may occupy, matching the Harness's default.
DEFAULT_MAX_BYTES = 65_536


#: Added to the opening marker when the block replaces an earlier one, so the
#: model can tell "this changes what you were told" from "this is the beginning".
UPDATED = " updated"

#: What detection matches, without the closing bracket: an updated block opens
#: with ``<workspace-instructions updated>``, which does not contain the plain
#: opening tag as a substring.
_MARKER = "<workspace-instructions"


def wrap(text: str, *, updated: bool = False) -> str:
    """The block as it appears in the transcript."""
    opening = f"<workspace-instructions{UPDATED if updated else ''}>"
    return f"{opening}\n{text}\n{INSTRUCTIONS_CLOSE}"


def injected(transcript: list[Message]) -> str | None:
    """The instruction text already in the conversation, if any.

    Returns the body of the *last* block, which is the one still in force: an
    updated block supersedes every earlier one. ``None`` means the conversation
    has never been given instructions.
    """
    found: str | None = None
    for message in transcript:
        for block in message.content:
            if not isinstance(block, TextBlock) or _MARKER not in block.text:
                continue
            body = block.text.split(">", 1)[-1]
            found = body.split(INSTRUCTIONS_CLOSE, 1)[0].strip()
    return found


def already_present(transcript: list[Message]) -> bool:
    """Whether this conversation has already been given its instructions."""
    return injected(transcript) is not None


def load_instructions(
    workspace: Workspace,
    *,
    directory: str = ".",
    filenames: tuple[str, ...] = INSTRUCTION_FILES,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> str:
    """Return the instruction chain for ``directory``, or ``""`` when there is none.

    The caller puts the result in a user message; this function only reads.
    """
    entries = _collect(workspace, directory=directory, filenames=filenames)
    if not entries:
        return ""

    entries = _drop_broad_until_fits(entries, max_bytes)
    return _render(entries)


def _collect(
    workspace: Workspace,
    *,
    directory: str,
    filenames: tuple[str, ...],
) -> list[tuple[str, str]]:
    """Instruction files from the root down to ``directory``, deduplicated."""
    target = workspace.resolve(directory)
    root = workspace.root
    if not target.is_relative_to(root):
        raise ValueError(f"{directory!r} is outside the workspace")

    directories = [root]
    current = root
    for part in target.relative_to(root).parts:
        current = current / part
        directories.append(current)

    collected: list[tuple[str, str]] = []
    seen: set[str] = set()
    for path in directories:
        relative = workspace.display(path)
        names = set(workspace.list_dir(relative))
        for filename in filenames:
            if filename not in names:
                continue
            location = filename if relative == "." else f"{relative}/{filename}"
            text = workspace.read_text(location).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            collected.append((location, text))
    return collected


def _drop_broad_until_fits(
    entries: list[tuple[str, str]],
    max_bytes: int,
) -> list[tuple[str, str]]:
    """Discard the broadest entries first; truncate the last one if it must."""
    remaining = list(entries)
    while len(remaining) > 1 and _size(remaining) > max_bytes:
        remaining.pop(0)

    if remaining and _size(remaining) > max_bytes:
        location, text = remaining[0]
        encoded = text.encode("utf-8")[:max_bytes]
        remaining[0] = (
            location,
            encoded.decode("utf-8", errors="ignore") + "\n\n[... truncated]",
        )
    return remaining


def _size(entries: list[tuple[str, str]]) -> int:
    return sum(len(text.encode("utf-8")) for _, text in entries)


def _render(entries: list[tuple[str, str]]) -> str:
    """One section per file, broadest first, headed by its workspace-relative path."""
    return "\n\n".join(f"# {location}\n\n{text}" for location, text in entries)
