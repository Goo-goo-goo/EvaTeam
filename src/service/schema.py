"""What this service accepts, as types.

Every input crosses FastAPI's validation before a handler runs, so a handler
receives values it can trust: no length checks, no clamping, no "is this really a
path". Unknown fields are refused, which turns a client typo into a 422 instead
of a silently ignored field.

Responses are typed too. They cost nothing at runtime and make the OpenAPI
document describe what actually comes back.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Path as PathParam
from pydantic import BaseModel, ConfigDict, Field

from contracts.chat import Message, Usage

__all__ = [
    "AppSettings",
    "ModelRef",
    "ModelOption",
    "ProviderInput",
    "ProviderListResponse",
    "ProviderRecord",
    "ModelSpecInput",
    "ProviderSummary",
    "BootstrapResponse",
    "ChangesResponse",
    "ConfigResponse",
    "ContextSummary",
    "DiffResponse",
    "FileParams",
    "FileResponse",
    "GitFile",
    "HealthResponse",
    "ProviderSummary",
    "RunRequest",
    "SESSION_ID",
    "SessionListParams",
    "SandboxSummary",
    "SessionDetail",
    "SessionId",
    "SessionModelResponse",
    "SessionSummary",
    "StopResponse",
    "ToolsSummary",
    "TreeParams",
    "UploadInput",
    "UploadRef",
    "UploadResponse",
    "TreeNode",
    "TreeResponse",
    "WorkspaceSummary",
]


#: Session ids are minted by this service, so the alphabet is ours to choose. The
#: pattern *is* the validation: nothing outside it can name a log file.
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,96}$")

SessionId = Annotated[str, PathParam(pattern=SESSION_ID.pattern)]


class _Strict(BaseModel):
    """Reject what we did not ask for, instead of dropping it."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- #
# Inputs
# --------------------------------------------------------------------------- #


class AppSettings(_Strict):
    """How the process was started, not what the config files said."""

    workspace: Path
    token: str | None = Field(
        default=None, description="Required as X-EvaTeam-Token when set."
    )
    #: 0 asks the OS for a free port.
    port: int = Field(default=8765, ge=0, le=65535)
    host: str = Field(default="127.0.0.1", min_length=1, max_length=255)


class UploadInput(_Strict):
    """One pasted or dropped image, already base64 in the request body.

    JSON rather than multipart: the browser has the bytes as a data URL anyway,
    and a second encoding format would only add a dependency to parse it.
    """

    filename: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(
        min_length=1, max_length=120, pattern=r"^image/[a-z0-9.+-]+$"
    )
    #: Base64 is a third larger than the bytes, so the schema cap sits above the
    #: router's 5 MB image limit and leaves the message to name the real bound.
    data_base64: str = Field(min_length=1, max_length=7_000_000)

    @property
    def size_bytes(self) -> int:
        return len(self.data_base64) * 3 // 4


class UploadRef(_Strict):
    """One image the run should send, as stored in the workspace."""

    path: str = Field(min_length=1, max_length=4096)
    mime_type: str = Field(min_length=1, max_length=120)


class UploadResponse(BaseModel):
    path: str
    mime_type: str
    bytes: int


class RunRequest(_Strict):
    content: str = Field(
        default="",
        max_length=200_000,
        description="What the user typed. Outer whitespace is trimmed.",
    )
    images: list[UploadRef] = Field(
        default_factory=list, max_length=12, description="At most 12 per turn."
    )


class TreeParams(_Strict):
    path: str = Field(default="", max_length=4096)
    depth: int = Field(default=3, ge=0, le=6)


class SessionListParams(_Strict):
    archived: bool = Field(
        default=False, description="List archived sessions instead of live ones."
    )


class FileParams(_Strict):
    path: str = Field(min_length=1, max_length=4096)


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #


class HealthResponse(BaseModel):
    ok: bool
    workspace: str
    version: str


class WorkspaceSummary(BaseModel):
    name: str
    path: str
    branch: str | None
    is_git: bool
    dirty: bool
    changes: int


class ProviderSummary(BaseModel):
    """The provider a run will use, as the UI shows it."""

    name: str
    model: str
    models: list[str]
    base_url: str | None
    max_input_tokens: int | None
    max_output_tokens: int | None


class ModelOption(BaseModel):
    provider: str
    name: str
    max_input_tokens: int | None
    max_output_tokens: int | None


class ProviderRecord(BaseModel):
    """One configured provider, as reported. The key never leaves the process."""

    name: str
    base_url: str | None
    default_model: str | None
    models: list[ModelOption]
    #: Whether a key is stored; the value is not readable, by design.
    has_key: bool
    is_default: bool


class ProviderInput(_Strict):
    """One provider, as submitted. A blank ``api_key`` keeps the stored one."""

    name: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.-]+$")
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str | None = Field(default=None, max_length=4096)
    default_model: str | None = Field(default=None, max_length=200)
    models: list[ModelSpecInput] = Field(default_factory=list)
    is_default: bool = False


class ModelSpecInput(_Strict):
    name: str = Field(min_length=1, max_length=200)
    max_input_tokens: int | None = Field(default=128_000, ge=0)
    max_output_tokens: int | None = Field(default=8192, ge=0)


class ProviderListResponse(BaseModel):
    providers: list[ProviderRecord]
    model_options: list[ModelOption]


class ModelRef(BaseModel):
    """A provider and model, used both to select and to report."""

    provider: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=200)


class ToolsSummary(BaseModel):
    preset: str
    names: list[str]


class SandboxSummary(BaseModel):
    mode: str
    root: str
    #: ``kernel`` when a subprocess wrapper enforces the policy, ``process`` when
    #: only the in-process checks do.
    bash: Literal["kernel", "process"]
    files: Literal["guarded", "open"]


class SessionSummary(BaseModel):
    id: str
    title: str
    preview: str
    created_at: str
    updated_at: str | None
    status: str
    messages: int
    archived: bool


class ContextSummary(BaseModel):
    tokens: int
    budget: int | None
    ratio: float | None
    threshold: float


class SessionModelResponse(BaseModel):
    session_id: str
    provider: str | None
    model: str | None


class SessionDetail(SessionSummary):
    #: Everything but the system prompt, which is rebuilt on restore rather than
    #: stored.
    messages: list[Message]
    usage: Usage
    rounds: int
    context: ContextSummary
    running: bool
    #: The session's own model, when it ever chose one.
    model: ModelRef | None = None


class ConfigResponse(BaseModel):
    workspace: WorkspaceSummary
    provider: ProviderSummary
    tools: ToolsSummary
    sandbox: SandboxSummary


class BootstrapResponse(ConfigResponse):
    sessions: list[SessionSummary]


class TreeNode(BaseModel):
    name: str
    path: str
    type: Literal["file", "dir"]
    children: list[TreeNode] = Field(default_factory=list)
    #: Set when the depth limit stopped the walk here rather than at a leaf.
    collapsed: bool = False


class TreeResponse(BaseModel):
    root: TreeNode
    truncated: bool


class FileResponse(BaseModel):
    path: str
    content: str
    truncated: bool
    bytes: int
    language: str


class GitFile(BaseModel):
    path: str
    status: str
    code: str
    additions: int
    deletions: int


class ChangesResponse(BaseModel):
    is_git: bool
    branch: str | None
    files: list[GitFile]
    additions: int
    deletions: int


class DiffResponse(BaseModel):
    path: str
    patch: str
    truncated: bool


class StopResponse(BaseModel):
    stopped: bool
