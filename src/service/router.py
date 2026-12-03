"""The HTTP surface: routes, and nothing else.

Transport is SSE, not WebSocket. A run is one-directional and finite: the client
posts a message and reads events until the stream closes. WebSocket would add a
framing layer and a connection lifecycle to carry bytes the loop already produces
as text.

Each handler receives inputs FastAPI has already validated against
:mod:`service.schema`; the shapes below are the contract, not a convention.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse as BinaryResponse
from fastapi.responses import StreamingResponse

from boot.boot_engine import save_providers
import base64
import uuid

from contracts.chat import ImageBlock, ImageSource, SystemMessage, TextBlock, UserMessage
from service import server as store
from service.schema import (
    BootstrapResponse,
    ModelOption,
    ModelRef,
    ProviderInput,
    ProviderListResponse,
    ProviderRecord,
    ChangesResponse,
    ConfigResponse,
    DiffResponse,
    FileParams,
    FileResponse,
    HealthResponse,
    RunRequest,
    SessionDetail,
    SessionId,
    SessionListParams,
    SessionModelResponse,
    SessionSummary,
    StopResponse,
    TreeParams,
    TreeResponse,
    UploadInput,
    UploadRef,
    UploadResponse,
)

if TYPE_CHECKING:  # the router only needs the type, never the object
    from service.server import AppState, LiveSession

__all__ = ["build_router"]


#: The largest file the read-only preview will return. The agent's own ``read``
#: tool has its own limit; this one exists so a single click cannot freeze the
#: renderer on a minified bundle.
PREVIEW_BYTES = 240_000

#: A diff larger than this is not a review, it is a download.
PATCH_BYTES = 500_000

#: How many entries a tree may carry before it says it stopped.
TREE_LIMIT = 600

#: Uploaded images live here, relative to the workspace root.
UPLOAD_DIR = ".evateam/uploads"

#: A single image the server will accept, after base64 decoding. Matched to what
#: model APIs accept per image, so an oversized file fails here with a clear
#: message instead of after the request has been built.
MAX_IMAGE_BYTES = 5 * 1024 * 1024

_ALLOWED_IMAGE = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

PREFIX = "/api"


def provider_list(state: AppState) -> dict:
    options = [
        ModelOption(
            provider=provider.name,
            name=spec.name,
            max_input_tokens=spec.max_input_tokens,
            max_output_tokens=spec.max_output_tokens,
        )
        for provider in state.config.providers
        for spec in provider.models
    ]
    records = [
        ProviderRecord(
            name=provider.name,
            base_url=provider.base_url,
            default_model=provider.default_model,
            models=[option for option in options if option.provider == provider.name],
            has_key=bool(provider.api_key),
            is_default=provider.name == state.config.provider().name,
        )
        for provider in state.config.providers
    ]
    return {"providers": records, "model_options": options}


def build_router(state: AppState) -> APIRouter:
    """Every route, bound to one service state."""
    router = APIRouter(prefix=PREFIX)

    # -- health / configuration ---------------------------------------------- #

    @router.get("/health", response_model=HealthResponse)
    def health() -> dict:
        return {
            "ok": True,
            "workspace": str(state.workspace.root),
            "version": "0.2.0",
        }

    def config_body() -> dict:
        return {
            "workspace": store.workspace_summary(state.workspace),
            "provider": store.provider_summary(state.round_runtime),
            "tools": {
                "preset": state.runtime.tools,
                "names": store.tool_names(state),
            },
            "sandbox": store.sandbox_summary(state.runtime),
        }

    @router.get("/bootstrap", response_model=BootstrapResponse)
    def bootstrap() -> dict:
        return {**config_body(), "sessions": store.sessions(state)}

    @router.get("/config", response_model=ConfigResponse)
    def config() -> dict:
        return config_body()

    # -- sessions ------------------------------------------------------------ #

    @router.get("/sessions", response_model=list[SessionSummary])
    def list_sessions(
        params: Annotated[SessionListParams, Query()],
    ) -> list[dict]:
        return store.sessions(state, archived=params.archived)

    @router.post("/sessions", response_model=SessionSummary)
    def create_session() -> dict:
        session_id = secrets.token_hex(12)
        live = state.draft(session_id)
        # A draft is deliberately not written: the first run creates the log, the
        # same lazy materialisation the storage layer uses everywhere.
        return store.session_summary(live, messages=0, preview="")

    @router.get("/sessions/{session_id}", response_model=SessionDetail)
    def session_detail(session_id: SessionId) -> dict:
        # ``session`` already walks live -> stored -> 404; a not-yet-on-disk draft
        # is caught by its live check before the store lookup.
        live = state.session(session_id)

        transcript = store.read_transcript(live)
        tokens = store.context_tokens(live, transcript)
        summary = store.session_summary(
            live,
            messages=sum(1 for m in transcript if not isinstance(m, SystemMessage)),
            preview=store.preview(transcript),
        )
        return {
            **summary,
            "messages": [
                message for message in transcript
                if not isinstance(message, SystemMessage)
            ],
            "usage": live.usage,
            "rounds": live.rounds,
            "context": store.context_summary(state.round_runtime, tokens),
            "running": store.is_running(live),
            "model": state.model_ref(session_id),
        }

    @router.post("/sessions/{session_id}/runs")
    async def run(session_id: SessionId, body: RunRequest) -> StreamingResponse:
        """Start a turn and stream its AG-UI events back as SSE."""
        known = session_id in state.store.sessions()
        live = state.session(session_id) if known else state.live.get(session_id)
        if live is None:
            live = state.draft(session_id)
        if store.is_running(live):
            raise HTTPException(status_code=409, detail="a run is already in progress")

        content = body.content.strip()
        if not content and not body.images:
            raise HTTPException(
                status_code=400, detail="a run needs text or at least one image"
            )

        blocks: list = []
        if content:
            blocks.append(TextBlock(text=content))
        for image in body.images:
            target = store.safe_path(state.workspace, image.path)
            if not target.is_file():
                raise HTTPException(
                    status_code=400, detail=f"no such image: {image.path}"
                )
            blocks.append(
                ImageBlock(
                    source=ImageSource(
                        kind="path", value=str(target), mime_type=image.mime_type
                    )
                )
            )

        message = UserMessage(content=blocks, created_at=datetime.now(UTC))
        store.ensure_log(state, live)
        live.log.message(message)

        queue: asyncio.Queue[str | None] = asyncio.Queue()
        live.queue = queue
        live.emitted_error = False
        task = asyncio.create_task(live.run(message, state.model_for(session_id)))
        live.running = task

        async def stream() -> AsyncIterator[str]:
            try:
                while True:
                    chunk = await queue.get()
                    if chunk is None:
                        break
                    yield chunk
            finally:
                if live.running is task and not task.done():
                    task.cancel()

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @router.get("/providers", response_model=ProviderListResponse)
    def list_providers() -> dict:
        return provider_list(state)

    @router.post("/providers", response_model=ProviderListResponse)
    def put_provider(body: ProviderInput) -> dict:
        """Add or replace one provider, then re-read the config.

        A blank ``api_key`` keeps whatever is stored: the UI cannot show the key
        back, so an empty field means "unchanged", not "clear it".
        """
        existing = {item.name: item for item in state.config.providers}
        previous = existing.get(body.name)
        key = body.api_key if body.api_key else (previous.api_key if previous else "")

        entry = {
            "name": body.name,
            "base_url": body.base_url,
            "api_key": key,
            "default_model": body.default_model,
            "models": [
                {
                    "name": spec.name,
                    "max_input_tokens": spec.max_input_tokens,
                    "max_output_tokens": spec.max_output_tokens,
                }
                for spec in body.models
            ],
        }

        saved = [
            {
                "name": item.name,
                "base_url": item.base_url,
                "api_key": item.api_key,
                "default_model": item.default_model,
                "models": [spec.model_dump() for spec in item.models],
            }
            for item in state.config.providers
            if item.name != body.name
        ]
        saved.append(entry)

        save_providers(
            saved,
            default=body.name if body.is_default else None,
        )
        state.reload()
        return provider_list(state)

    @router.delete("/providers/{name}", response_model=ProviderListResponse)
    def delete_provider(name: str) -> dict:
        if all(item.name != name for item in state.config.providers):
            raise HTTPException(status_code=404, detail="no such provider")
        remaining = [
            {
                "name": item.name,
                "base_url": item.base_url,
                "api_key": item.api_key,
                "default_model": item.default_model,
                "models": [spec.model_dump() for spec in item.models],
            }
            for item in state.config.providers
            if item.name != name
        ]
        save_providers(remaining)
        state.reload()
        return provider_list(state)

    @router.post("/sessions/{session_id}/model", response_model=SessionModelResponse)
    def set_session_model(session_id: SessionId, body: ModelRef) -> dict:
        try:
            state.config.model_spec(body.provider, body.model)
        except LookupError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        live = state.session(session_id) if session_id in state.store.sessions() else state.draft(session_id)
        store.ensure_log(state, live)
        live.log.model(body.provider, body.model)
        return {"session_id": session_id, "provider": body.provider, "model": body.model}

    @router.post("/sessions/{session_id}/archive", response_model=SessionSummary)
    def archive_session(session_id: SessionId) -> dict:
        live = state.session(session_id)
        live.log.archive()
        transcript = store.read_transcript(live)
        return store.session_summary(
            live,
            messages=sum(1 for m in transcript if not isinstance(m, SystemMessage)),
            preview=store.preview(transcript),
            archived=True,
        )

    @router.post("/sessions/{session_id}/unarchive", response_model=SessionSummary)
    def unarchive_session(session_id: SessionId) -> dict:
        live = state.session(session_id)
        live.log.unarchive()
        transcript = store.read_transcript(live)
        return store.session_summary(
            live,
            messages=sum(1 for m in transcript if not isinstance(m, SystemMessage)),
            preview=store.preview(transcript),
            archived=False,
        )

    @router.post("/sessions/{session_id}/stop", response_model=StopResponse)
    async def stop(session_id: SessionId) -> dict:
        live: LiveSession | None = state.live.get(session_id)
        if live is None or live.running is None or live.running.done():
            return {"stopped": False}
        live.running.cancel()
        return {"stopped": True}

    # -- uploads ------------------------------------------------------------- #

    @router.post("/uploads", response_model=UploadResponse)
    def upload(body: UploadInput) -> dict:
        suffix = _ALLOWED_IMAGE.get(body.mime_type)
        if suffix is None:
            raise HTTPException(
                status_code=415,
                detail=f"unsupported image type {body.mime_type!r}",
            )

        try:
            data = base64.b64decode(body.data_base64, validate=True)
        except Exception as exc:  # noqa: BLE001 - the reason is the message
            raise HTTPException(status_code=400, detail="not valid base64") from exc
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"image is larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB",
            )

        name = f"{uuid.uuid4().hex}{suffix}"
        target = state.workspace.root / UPLOAD_DIR / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return {
            "path": f"{UPLOAD_DIR}/{name}",
            "mime_type": body.mime_type,
            "bytes": len(data),
        }

    @router.get("/uploads/{name}")
    def read_upload(name: str) -> BinaryResponse:
        # ``name`` is a bare filename: the path join below cannot escape the
        # directory because a separator is rejected first.
        if "/" in name or "\\" in name or name.startswith("."):
            raise HTTPException(status_code=400, detail="invalid upload name")
        target = state.workspace.root / UPLOAD_DIR / name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="no such image")
        suffix = target.suffix.lower()
        media = next(
            (mime for mime, ext in _ALLOWED_IMAGE.items() if ext == suffix),
            "application/octet-stream",
        )
        return BinaryResponse(target, media_type=media)

    # -- workspace ----------------------------------------------------------- #

    @router.get("/workspace/tree", response_model=TreeResponse)
    def workspace_tree(params: Annotated[TreeParams, Query()]) -> dict:
        root = store.safe_path(state.workspace, params.path)
        if not root.is_dir():
            raise HTTPException(status_code=400, detail="not a directory")
        counter = [0]
        truncated = [False]
        node = store.walk_tree(
            state.workspace,
            root,
            depth=params.depth,
            counter=counter,
            truncated=truncated,
            limit=TREE_LIMIT,
        )
        return {"root": node, "truncated": truncated[0]}

    @router.get("/workspace/file", response_model=FileResponse)
    def workspace_file(params: Annotated[FileParams, Query()]) -> dict:
        target = store.safe_path(state.workspace, params.path)
        if not target.is_file():
            raise HTTPException(status_code=404, detail="no such file")
        try:
            text = state.workspace.read_text(params.path)
        except UnicodeDecodeError:
            raise HTTPException(status_code=415, detail="not a text file") from None
        except Exception as exc:  # noqa: BLE001 - the reason is the message
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        clipped = text[:PREVIEW_BYTES]
        return {
            "path": store.relative(state.workspace.root, target),
            "content": clipped,
            "truncated": len(clipped) != len(text),
            "bytes": target.stat().st_size,
            "language": store.language(target),
        }

    @router.get("/workspace/changes", response_model=ChangesResponse)
    def workspace_changes() -> dict:
        return store.git_state(state.workspace.root)

    @router.get("/workspace/diff", response_model=DiffResponse)
    def workspace_diff(params: Annotated[FileParams, Query()]) -> dict:
        target = store.safe_path(state.workspace, params.path)
        relative = store.relative(state.workspace.root, target)
        patch = store.git_diff(state.workspace.root, relative)
        return {
            "path": relative,
            "patch": patch[:PATCH_BYTES],
            "truncated": len(patch) > PATCH_BYTES,
        }

    return router
