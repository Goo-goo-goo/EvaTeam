"""The state a request works on.

Nothing here answers HTTP: a session is created, resumed, or asked for by id, and
the module stays usable without a request. Routes live in :mod:`service.router`,
and the process itself starts in :mod:`main`.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ag_ui.core import BaseEvent, CustomEvent, RunErrorEvent
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from boot.boot_engine import build_runtime, load_settings, round_config
from contracts.chat import Message, SystemMessage, Usage, UserMessage
from loop.loop_engine import LoopEngine
from runtime.config import RoundRuntimeConfig, RuntimeConfig
from runtime.fs.local import LocalWorkspace
from runtime.meter import estimate_transcript
from runtime.session import Session
from runtime.session_store import SessionLog, SessionStore
from boot.settings import Settings
from service.schema import SESSION_ID, AppSettings

__all__ = ["AppState", "EngineBridge", "LiveSession", "build_state", "create_app"]


_encoder = EventEncoder()


@dataclass
class LiveSession:
    """One engine, its log, and at most one run in flight."""

    session_id: str
    created_at: datetime
    engine: LoopEngine
    log: SessionLog
    usage: Usage = field(default_factory=Usage)
    rounds: int = 0
    running: asyncio.Task[None] | None = None
    queue: asyncio.Queue[str | None] | None = None
    emitted_error: bool = False

    # -- event transport ---------------------------------------------------- #

    def emit(self, event: BaseEvent) -> None:
        if isinstance(event, RunErrorEvent):
            self.emitted_error = True
        if self.queue is not None:
            self.queue.put_nowait(_encoder.encode(event))

    # -- durable seams ------------------------------------------------------ #

    def record_round(self, round_) -> None:  # noqa: ANN001 - Round lives in runtime
        self.log.round(round_)
        self.usage = self.usage + round_.usage
        self.rounds += 1
        tokens = self.engine.meter.measure(self.engine.history_transcript)
        budget = (
            self.engine.current_model.max_input_tokens
            if self.engine.current_model
            else None
        )
        # The meter's number is anchored on billed usage; the transcript alone
        # cannot reproduce it after a restart. Store it next to the round.
        self.log.context(tokens, budget)
        self.emit(
            CustomEvent(
                name="evateam.round",
                value={
                    "round": round_.index,
                    "usage": round_.usage.model_dump(mode="json"),
                    "total": self.usage.model_dump(mode="json"),
                    "context_tokens": tokens,
                    "context_budget": budget,
                    "stop_reason": round_.stop_reason,
                },
            )
        )

    def record_compact(self, transcript: list[Message]) -> None:
        self.log.checkpoint(transcript)

    # -- run ---------------------------------------------------------------- #

    async def run(self, message: UserMessage, round_runtime: RoundRuntimeConfig) -> None:
        assert self.queue is not None
        try:
            await self.engine.single_turn([message], round_runtime)
            self.log.end("idle")
        except asyncio.CancelledError:
            self.log.end("idle")
            self.emit(CustomEvent(name="evateam.cancelled", value={}))
            raise
        except Exception as exc:  # noqa: BLE001 - the stream is the error channel
            self.log.end("failed")
            if not self.emitted_error:
                self.emit(RunErrorEvent(message=str(exc), code=type(exc).__name__))
            # The process keeps the engine around for the next attempt. Rebuild
            # its transcript from the log so a failure before ingest cannot leave
            # the engine missing a message the log already has.
            try:
                self.engine.restore(self.log.transcript(), round_runtime)
            except Exception:  # noqa: BLE001 - a failed run stays failed
                pass
        finally:
            assert self.queue is not None
            self.queue.put_nowait(None)


@dataclass
class EngineBridge:
    """The one mutable link between an engine's callbacks and its session.

    ``LoopEngine`` is constructed before its ``LiveSession`` (it needs the
    callbacks) and the session needs the engine. A one-field holder is the
    smallest honest way to close that cycle; either side may be built first.
    """

    live: LiveSession | None = None


@dataclass
class AppState:
    """Everything a request may need, built once at startup."""

    settings: AppSettings
    runtime: RuntimeConfig
    round_runtime: RoundRuntimeConfig
    workspace: LocalWorkspace
    store: SessionStore
    #: The config files, re-read after a provider edit so the next run sees it.
    config: Settings = field(default_factory=Settings)
    live: dict[str, LiveSession] = field(default_factory=dict)

    # -- model selection ----------------------------------------------------- #

    def reload(self) -> None:
        """Re-read the config files and re-derive what they feed.

        Editing providers can leave none configured. That is a valid state to
        save; it is not a reason to fail the request that saved it, so the last
        usable run config stays until a provider exists again.
        """
        self.config = load_settings(Path(self.workspace.root))
        try:
            self.round_runtime = round_config(self.config)
        except LookupError:
            pass

    def model_ref(self, session_id: str) -> dict[str, str] | None:
        """The session's own choice, as the UI stores it."""
        chosen = self.store.log(session_id).selected_model()
        if chosen is None:
            return None
        return {"provider": chosen[0], "model": chosen[1]}

    def model_for(self, session_id: str) -> RoundRuntimeConfig:
        """The config a run on this session should use.

        A session that chose a model keeps it; one that never did follows the
        file. A choice naming a provider that has since been deleted falls back
        instead of failing the turn -- the provider list is editable, so a stale
        choice is a normal state, not a corrupt one.
        """
        chosen = self.store.log(session_id).selected_model()
        if chosen is None:
            return self.round_runtime
        provider, model = chosen
        try:
            return round_config(self.config, provider=provider, model=model)
        except LookupError:
            return self.round_runtime

    # -- sessions ----------------------------------------------------------- #

    def session(self, session_id: str) -> LiveSession:
        if not SESSION_ID.match(session_id):
            raise HTTPException(status_code=400, detail="invalid session id")
        existing = self.live.get(session_id)
        if existing is not None:
            return existing

        if session_id not in self.store.sessions():
            raise HTTPException(status_code=404, detail="no such session")

        stored = self.store.load(session_id)
        log = self.store.log(session_id)
        live = self._new_live(
            session_id,
            created_at=stored.created_at,
            log=log,
            usage=usage_from_log(log),
            rounds=sum(1 for event in log.events() if event.get("type") == "round"),
        )
        live.engine.restore(stored.transcript, self.round_runtime)
        return live

    def draft(self, session_id: str) -> LiveSession:
        if not SESSION_ID.match(session_id):
            raise HTTPException(status_code=400, detail="invalid session id")
        existing = self.live.get(session_id)
        if existing is not None:
            return existing
        return self._new_live(
            session_id,
            created_at=datetime.now(UTC),
            log=self.store.log(session_id),
        )

    def _new_live(
        self,
        session_id: str,
        *,
        created_at: datetime,
        log: SessionLog,
        usage: Usage | None = None,
        rounds: int = 0,
    ) -> LiveSession:
        bridge = EngineBridge()
        engine = LoopEngine(
            self.runtime,
            emit=lambda event: bridge.live.emit(event) if bridge.live else None,
            on_round=lambda round_: (
                bridge.live.record_round(round_) if bridge.live else None
            ),
            on_compact=lambda transcript: (
                bridge.live.record_compact(transcript) if bridge.live else None
            ),
        )
        live = LiveSession(
            session_id=session_id,
            created_at=created_at,
            engine=engine,
            log=log,
            usage=usage or Usage(),
            rounds=rounds,
        )
        bridge.live = live
        self.live[session_id] = live
        return live

    def engine_for(self) -> LoopEngine:
        """A detached engine, for reading the resolved tool preset."""
        return LoopEngine(self.runtime)


# --------------------------------------------------------------------------- #
# Application
# --------------------------------------------------------------------------- #


def create_app(state: AppState) -> FastAPI:
    """Assemble the service: guard, routes, and nothing else."""
    app = FastAPI(
        title="EvaTeam",
        version="0.2.0",
        docs_url=None,
        redoc_url=None,
    )
    app.state.eva = state

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _guard(request: Request, call_next):  # noqa: ANN001, ANN202
        token = state.settings.token
        if token and request.method != "OPTIONS" and request.url.path != "/api/health":
            supplied = request.headers.get(
                "x-evateam-token"
            ) or request.query_params.get("token")
            if not supplied or not secure_compare(supplied, token):
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)

    # Imported here, not at module scope: the router needs these helpers, and
    # this module must finish defining them before that import runs.
    from service.router import build_router

    app.include_router(build_router(state))
    return app


# --------------------------------------------------------------------------- #
# View helpers
# --------------------------------------------------------------------------- #


def secure_compare(supplied: str, expected: str) -> bool:
    """Constant-time compare, so a wrong token leaks nothing by timing."""
    import secrets

    return secrets.compare_digest(supplied, expected)


def ensure_log(state: AppState, live: LiveSession) -> None:
    """Write the header the first time this session is actually used.

    A session from ``POST /api/sessions`` is a draft: it has an id and nothing
    else. Materialising it on the first run keeps empty conversations out of the
    session list.
    """
    if live.log.header() is None:
        state.store.start(
            Session(session_id=live.session_id, created_at=live.created_at),
            runtime=state.runtime,
        )


def read_transcript(live: LiveSession) -> list[Message]:
    """The conversation as stored, or as held when nothing was stored yet."""
    if live.log.header() is None:
        return list(live.engine.history_transcript)
    return live.log.transcript()


def sessions(state: AppState, *, archived: bool = False) -> list[dict[str, Any]]:
    """Stored sessions with the requested archive state, newest first."""
    items: list[dict[str, Any]] = []
    for session_id in state.store.sessions():
        try:
            log = state.store.log(session_id)
            if log.archived() != archived:
                continue

            live = state.live.get(session_id)
            if live is None:
                stored = state.store.load(session_id)
                summary = {
                    "id": session_id,
                    "title": title(stored.transcript),
                    "preview": preview(stored.transcript),
                    "updated_at": stored.updated_at.isoformat()
                    if stored.updated_at
                    else None,
                    "created_at": stored.created_at.isoformat(),
                    "status": "running"
                    if session_id in state.live and is_running(state.live[session_id])
                    else stored.status,
                    "messages": sum(
                        1 for m in stored.transcript if not isinstance(m, SystemMessage)
                    ),
                    "archived": archived,
                }
            else:
                transcript = read_transcript(live)
                summary = session_summary(
                    live,
                    messages=sum(
                        1 for m in transcript if not isinstance(m, SystemMessage)
                    ),
                    preview=preview(transcript),
                    archived=archived,
                )
            items.append(summary)
        except Exception:  # noqa: BLE001 - one broken log must not hide the rest
            continue
    items.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
    return items


def session_summary(
    live: LiveSession, *, messages: int, preview: str, archived: bool = False
) -> dict[str, Any]:
    transcript = read_transcript(live)
    updated = (
        datetime.fromtimestamp(live.log.path.stat().st_mtime, tz=UTC).isoformat()
        if live.log.path.exists()
        else live.created_at.isoformat()
    )
    return {
        "id": live.session_id,
        "title": title(transcript),
        "preview": preview,
        "created_at": live.created_at.isoformat(),
        "updated_at": updated,
        "status": "running" if is_running(live) else last_status(live.log),
        "messages": messages,
        "archived": archived,
    }


def last_status(log: SessionLog) -> str:
    status = "idle"
    if log.header() is None:
        return status
    for event in log.events():
        if event.get("type") == "end":
            status = event.get("status") or "idle"
    return status


def is_running(live: LiveSession) -> bool:
    return live.running is not None and not live.running.done()


def title(transcript: list[Message]) -> str:
    """The first user message, short enough for a sidebar."""
    for message in transcript:
        if isinstance(message, UserMessage):
            flat = " ".join(message.text.split())
            if flat:
                first = flat.split(". ", 1)[0].rstrip(" .!?")
                return first if len(first) <= 56 else f"{first[:55].rstrip()}…"
    return "New thread"


def preview(transcript: list[Message]) -> str:
    for message in transcript:
        if isinstance(message, UserMessage):
            flat = " ".join(message.text.split())
            if flat:
                return flat[:120]
    return ""


def usage_from_log(log: SessionLog) -> Usage:
    """The billed total a restored session starts counting from."""
    total = Usage()
    for event in log.events():
        if event.get("type") != "round":
            continue
        raw = event.get("usage") or {}
        total = total + Usage(
            input_tokens=raw.get("input_tokens", 0),
            output_tokens=raw.get("output_tokens", 0),
            cache_read_tokens=raw.get("cache_read_tokens", 0),
            cache_write_tokens=raw.get("cache_write_tokens", 0),
            reasoning_tokens=raw.get("reasoning_tokens", 0),
        )
    return total


def context_tokens(live: LiveSession, transcript: list[Message]) -> int:
    """The meter's last recorded size, or the best reconstruction for an old log."""
    tokens: int | None = None
    if live.log.header() is not None:
        for event in live.log.events():
            if event.get("type") == "context" and isinstance(event.get("tokens"), int):
                tokens = event["tokens"]
    if tokens is not None:
        return tokens

    # Logs written before the context event existed only carry per-round usage.
    # Input plus output is a close upper bound for what the next request holds.
    last = None
    if live.log.header() is not None:
        for event in live.log.events():
            if event.get("type") == "round":
                last = event.get("usage") or last
    if isinstance(last, dict):
        return int(last.get("input_tokens", 0)) + int(last.get("output_tokens", 0))
    return estimate_transcript(transcript)


# -- summaries -------------------------------------------------------------- #


def workspace_summary(workspace: LocalWorkspace) -> dict[str, Any]:
    git = git_state(workspace.root)
    return {
        "name": workspace.root.name,
        "path": str(workspace.root),
        "branch": git["branch"],
        "is_git": git["is_git"],
        "dirty": len(git["files"]) > 0,
        "changes": len(git["files"]),
    }


def provider_summary(config: RoundRuntimeConfig) -> dict[str, Any]:
    provider = config.provider_config
    model = provider.model()
    return {
        "name": provider.name,
        "model": model.model_name,
        "models": provider.list_models(),
        "base_url": provider.base_url,
        "max_input_tokens": model.max_input_tokens,
        "max_output_tokens": model.max_output_tokens,
    }


def sandbox_summary(runtime: RuntimeConfig) -> dict[str, Any]:
    policy = runtime.sandbox_policy
    kernel = policy.mode != "full-access" and sys.platform == "darwin"
    return {
        "mode": policy.mode,
        "root": str(policy.root),
        "bash": "kernel" if kernel else "process",
        "files": "guarded" if policy.mode != "full-access" else "open",
    }


def context_summary(
    config: RoundRuntimeConfig, tokens: int | None = None
) -> dict[str, Any]:
    model = config.provider_config.model()
    budget = model.max_input_tokens
    used = 0 if tokens is None else tokens
    return {
        "tokens": used,
        "budget": budget,
        "ratio": (used / budget) if budget else None,
        "threshold": 0.8,
    }


def tool_names(state: AppState) -> list[str]:
    try:
        return state.engine_for().tools.names()
    except Exception:  # noqa: BLE001 - a broken preset should not blank the API
        return []


# --------------------------------------------------------------------------- #
# Filesystem helpers
# --------------------------------------------------------------------------- #


def safe_path(workspace: LocalWorkspace, raw: str) -> Path:
    """Resolve a caller-supplied path, refusing anything outside the root."""
    try:
        target = workspace.resolve(raw or ".")
    except Exception as exc:  # noqa: BLE001 - the reason is the message
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not target.is_relative_to(workspace.root):
        raise HTTPException(status_code=400, detail="path escapes the workspace")
    return target


def relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def walk_tree(
    workspace: LocalWorkspace,
    path: Path,
    *,
    depth: int,
    counter: list[int],
    truncated: list[bool],
    limit: int,
) -> dict[str, Any]:
    """One directory, nested ``depth`` levels, capped by ``limit``.

    ``counter`` and ``truncated`` are lists because the walk is recursive and the
    budget is shared across branches; a subtree that hits the cap sets the flag
    and the caller reports it.
    """
    counter[0] += 1
    if counter[0] > limit:
        truncated[0] = True
        return {
            "name": path.name or ".",
            "path": relative(workspace.root, path),
            "type": "dir",
            "children": [],
        }
    if not path.is_dir():
        return {
            "name": path.name,
            "path": relative(workspace.root, path),
            "type": "file",
        }
    if depth <= 0:
        return {
            "name": path.name or ".",
            "path": relative(workspace.root, path),
            "type": "dir",
            "children": [],
            "collapsed": True,
        }
    children: list[dict[str, Any]] = []
    try:
        entries = sorted(
            path.iterdir(),
            key=lambda entry: (not entry.is_dir(), entry.name.lower()),
        )
    except OSError:
        entries = []
    for entry in entries:
        if workspace.is_ignored(entry):
            continue
        # The tree is a curated coding view, not a file browser. Dot directories
        # (.git, .agents, .claude, .vscode) stay out of it; the agent can still
        # read them by path.
        if entry.is_dir() and entry.name.startswith("."):
            continue
        if counter[0] >= limit:
            truncated[0] = True
            break
        children.append(
            walk_tree(
                workspace,
                entry,
                depth=depth - 1,
                counter=counter,
                truncated=truncated,
                limit=limit,
            )
        )
    return {
        "name": path.name or ".",
        "path": relative(workspace.root, path),
        "type": "dir",
        "children": children,
    }


LANGUAGES = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".json": "json",
    ".css": "css",
    ".html": "html",
    ".md": "markdown",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sh": "bash",
    ".sql": "sql",
    ".rs": "rust",
    ".go": "go",
}


def language(path: Path) -> str:
    return LANGUAGES.get(path.suffix.lower(), "text")


# --------------------------------------------------------------------------- #
# Git helpers
# --------------------------------------------------------------------------- #


def git(
    root: Path, *args: str, timeout: float = 5.0
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
    )


def git_state(root: Path) -> dict[str, Any]:
    """Branch, changed files, and the size of the change."""
    empty = {
        "is_git": False,
        "branch": None,
        "files": [],
        "additions": 0,
        "deletions": 0,
    }
    if not (root / ".git").exists():
        return empty
    try:
        inside = git(root, "rev-parse", "--is-inside-work-tree")
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return empty
        branch = git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        status = git(root, "status", "--porcelain=v1", "--untracked-files=normal")
        lines = [line for line in status.stdout.splitlines() if line]
        stats = numstat(root)
        files: list[dict[str, Any]] = []
        for line in lines:
            code = line[:2]
            rest = line[3:]
            if " -> " in rest:
                rest = rest.split(" -> ", 1)[1]
            additions, deletions = stats.get(rest, (0, 0))
            if code == "??":
                additions = line_count(root / rest)
            files.append(
                {
                    "path": rest,
                    "status": status_label(code),
                    "code": code.strip() or "?",
                    "additions": additions,
                    "deletions": deletions,
                }
            )
        return {
            "is_git": True,
            "branch": branch or "HEAD",
            "files": files,
            "additions": sum(f["additions"] for f in files),
            "deletions": sum(f["deletions"] for f in files),
        }
    except (OSError, subprocess.SubprocessError):
        return empty


def numstat(root: Path) -> dict[str, tuple[int, int]]:
    """Added and removed lines per file, working tree plus index."""
    result: dict[str, tuple[int, int]] = {}
    commands = [
        ("diff", "--numstat"),
        ("diff", "--cached", "--numstat"),
    ]
    for command in commands:
        try:
            proc = git(root, *command)
        except (OSError, subprocess.SubprocessError):
            continue
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            added, removed, name = parts[0], parts[1], parts[2]
            current = result.get(name, (0, 0))
            result[name] = (
                current[0] + (int(added) if added.isdigit() else 0),
                current[1] + (int(removed) if removed.isdigit() else 0),
            )
    return result


def status_label(code: str) -> str:
    if code == "??":
        return "added"
    if "D" in code:
        return "deleted"
    if "R" in code:
        return "renamed"
    if "A" in code:
        return "added"
    if "M" in code:
        return "modified"
    return "changed"


def line_count(path: Path) -> int:
    try:
        if path.stat().st_size > 2_000_000:
            return 0
        return len(path.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return 0


def git_diff(root: Path, relative_path: str) -> str:
    """The patch for one path, against HEAD, index, or nothing at all."""
    try:
        proc = git(
            root, "diff", "HEAD", "--no-color", "--unified=3", "--", relative_path
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        staged = git(
            root, "diff", "--cached", "--no-color", "--unified=3", "--", relative_path
        )
        working = git(
            root, "diff", "--no-color", "--unified=3", "--", relative_path
        )
        if staged.stdout or working.stdout:
            return staged.stdout + working.stdout
    except (OSError, subprocess.SubprocessError):
        pass

    # An untracked file has no diff; present it as one so the review surface is
    # the same for new and existing work.
    target = root / relative_path
    if target.is_file():
        try:
            if target.stat().st_size > 2_000_000:
                return ""
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        body = "\n".join(f"+{line}" for line in lines)
        return (
            f"--- /dev/null\n+++ b/{relative_path}\n"
            f"@@ -0,0 +1,{len(lines)} @@\n{body}\n"
        )
    return ""


# --------------------------------------------------------------------------- #
# Startup
# --------------------------------------------------------------------------- #


def build_state(settings: AppSettings) -> AppState:
    root = settings.workspace.expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"workspace is not a directory: {root}")
    config = load_settings(root)
    runtime = build_runtime(config, root)
    workspace = LocalWorkspace(runtime.workspace_config, policy=runtime.sandbox_policy)
    return AppState(
        settings=settings.model_copy(update={"workspace": root}),
        runtime=runtime,
        round_runtime=round_config(config),
        workspace=workspace,
        store=SessionStore(workspace),
        config=config,
    )
