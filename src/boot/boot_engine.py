"""Program start: read the config files, create them when missing.

Two files, one per scope:

``~/.evateam/config.toml``            who you are: which provider, which key,
                                      which model. Shared by every project.
``<workspace>/.evateam/config.toml``  what this project needs: tool preset, sandbox
                                      mode, and optionally a different model.

A workspace file wins over the user file, and ``EVATEAM_API_KEY`` wins over both --
so a CI job can inject a key without editing anything a person owns.

The API key lives in the user file, in the clear. That is a deliberate copy of how
``~/.claude.json`` does it: one place to look, no separate credential store to
build. The file is created with mode 0600, which stops another *user* reading it
and does nothing about the agent, whose shell tools run as you.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

import tomli_w

from boot.settings import Settings
from runtime.config import RoundRuntimeConfig, RuntimeConfig
from runtime.fs.config import DEFAULT_IGNORE, WorkspaceConfig
from runtime.provider.provider import (
    CostConfig,
    InferenceConfig,
    ModelConfig,
    ProviderConfig,
)
from runtime.sandbox import SandboxPolicy

__all__ = [
    "BootEngine",
    "WorkSpaceBootEngine",
    "load_runtime_config",
    "load_settings",
    "round_config",
    "save_providers",
]


USER_TEMPLATE = """\
# EvaTeam user settings. Applies to every workspace.

default_provider = "deepseek"

# Readable by you alone (mode 0600). EVATEAM_API_KEY overrides the stored key.
[[providers]]
name = "deepseek"
base_url = "https://api.deepseek.com/v1"
api_key = ""
default_model = "deepseek-chat"

[[providers.models]]
name = "deepseek-chat"
# The window compaction budgets against. Empty leaves compaction off.
max_input_tokens = 128000
max_output_tokens = 8192
"""


WORKSPACE_TEMPLATE = """\
# EvaTeam settings for this workspace. Overrides the user file.

[tools]
# basic = read/write; read_only = read/grep/find/ls;
# coding = read/write/edit/bash
preset = "coding"

[sandbox]
# read-only | workspace-write | full-access
mode = "workspace-write"

# Pin this project to one provider/model. Omit to follow the user default.
# default_provider = "deepseek"


# -- not implemented yet ------------------------------------------------ #
# The shapes below are the ones these settings will take. They are commented
# out because nothing reads them: writing them active would look like
# configuration that works.

# [mcp]
# # Servers are started on demand and their tools join the preset's own.
# servers = [
#   { name = "filesystem", command = "npx",
#     args = ["-y", "@modelcontextprotocol/server-filesystem", "."] },
#   { name = "remote", url = "https://example.com/mcp",
#     headers = { Authorization = "Bearer ..." } },
# ]

# [skills]
# # Extra directories to search, on top of .evateam/skills and ~/.evateam/skills.
# paths = ["skills"]
"""


class BootEngine:
    """The user-level file: ``~/.evateam/config.toml``."""

    def __init__(self, home: Path | None = None) -> None:
        self.path = (home or Path.home()) / ".evateam" / "config.toml"

    def ensure(self) -> Path:
        """Create the file if it is missing, and return its path.

        Never rewrites an existing file: it holds settings a person chose, and a
        template is only ever a starting point.
        """
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(USER_TEMPLATE, encoding="utf-8")
            # The file holds a key; other users have no business reading it.
            self.path.chmod(0o600)
        return self.path

    def load(self) -> dict[str, Any]:
        return _read(self.ensure())


class WorkSpaceBootEngine:
    """The workspace-level file: ``<workspace>/.evateam/config.toml``."""

    def __init__(self, workspace_dir: str | Path) -> None:
        self.workspace_dir = Path(workspace_dir).expanduser().resolve()
        self.path = self.workspace_dir / ".evateam" / "config.toml"

    def ensure(self) -> Path:
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(WORKSPACE_TEMPLATE, encoding="utf-8")
        return self.path

    def load(self) -> dict[str, Any]:
        return _read(self.ensure())


def load_runtime_config(
    workspace_dir: str | Path = ".",
    *,
    home: Path | None = None,
) -> tuple[RuntimeConfig, RoundRuntimeConfig]:
    """Read both files and build the configs a session starts on."""
    settings = load_settings(workspace_dir, home=home)
    runtime = build_runtime(settings, workspace_dir)
    return runtime, round_config(settings)


def build_runtime(settings: Settings, workspace_dir: str | Path) -> RuntimeConfig:
    """Everything about the workspace: where it is, what tools, what confinement."""
    root = Path(workspace_dir).expanduser().resolve()
    return RuntimeConfig(
        tools=settings.tools.preset,
        workspace_config=WorkspaceConfig(root=root, ignore=list(DEFAULT_IGNORE)),
        sandbox_policy=SandboxPolicy(root=root, mode=settings.sandbox.mode),
    )


def round_config(
    settings: Settings,
    *,
    provider: str | None = None,
    model: str | None = None,
) -> RoundRuntimeConfig:
    """The per-run half: who answers, and with how large a window.

    Separated from :func:`build_runtime` because it is the part that changes
    between turns -- a session can switch models without its workspace changing.
    """
    chosen = settings.provider(provider)
    spec = settings.model_spec(chosen.name, model)

    provider_config = ProviderConfig(
        name=chosen.name,
        # The environment wins so a CI job can inject a key without touching a
        # file a person owns.
        api_key=os.environ.get("EVATEAM_API_KEY") or chosen.api_key,
        base_url=chosen.base_url,
        models=[
            ModelConfig(
                model_name=entry.name,
                cost=CostConfig(),
                support_vision=entry.support_vision,
                support_function_calling=entry.support_function_calling,
                max_input_tokens=entry.max_input_tokens,
                max_output_tokens=entry.max_output_tokens,
            )
            for entry in chosen.models
        ]
        or [
            ModelConfig(
                model_name=spec.name,
                cost=CostConfig(),
                max_input_tokens=spec.max_input_tokens,
                max_output_tokens=spec.max_output_tokens,
            )
        ],
        default_model=spec.name,
    )
    return RoundRuntimeConfig(
        provider_config=provider_config,
        inference_config=InferenceConfig(),
    )


def load_settings(
    workspace_dir: str | Path = ".",
    *,
    home: Path | None = None,
) -> Settings:
    """Both files, merged and validated.

    Merged as raw tables before validating, not as models: a workspace file that
    only sets ``[tools]`` must still be valid, and a model built from it alone
    would have to invent every other field.
    """
    workspace_dir = Path(workspace_dir).expanduser().resolve()
    user = BootEngine(home).load()
    project = WorkSpaceBootEngine(workspace_dir).load()
    return Settings.model_validate(_upgrade(_merge(user, project)))


def save_providers(
    providers: list[dict[str, Any]],
    *,
    default: str | None = None,
    home: Path | None = None,
) -> Settings:
    """Rewrite the user file's provider tables, keeping everything else.

    The file is machine-written from here on, so the template's comments are
    replaced by structure. That is the cost of editing configuration from the UI,
    and it is why the rest of the file is read back and re-emitted rather than
    rebuilt from defaults.
    """
    engine = BootEngine(home)
    path = engine.ensure()
    raw = _read(path)

    raw = _upgrade(raw)
    raw["providers"] = providers

    # The default must name something that still exists. Deleting the provider it
    # pointed at is a normal edit, and a dangling name would make every run fail
    # with a lookup error that says nothing about the delete that caused it.
    names = [entry.get("name") for entry in providers]
    if default is not None:
        raw["default_provider"] = default
    elif raw.get("default_provider") not in names:
        if names:
            raw["default_provider"] = names[0]
        else:
            raw.pop("default_provider", None)

    path.write_text(_dump(raw), encoding="utf-8")
    path.chmod(0o600)
    return Settings.model_validate(raw)


# -- helpers ---------------------------------------------------------------- #


def _upgrade(raw: dict[str, Any]) -> dict[str, Any]:
    """Accept the single-provider file this project shipped first.

    ``[provider]`` named one endpoint and ``[model]`` held its window. Files in
    that shape are folded into the list form here, so an existing install does not
    have to be edited by hand.
    """
    if "providers" in raw:
        return raw

    legacy = raw.pop("provider", None)
    if not isinstance(legacy, dict):
        return raw

    window = raw.pop("model", None) or {}
    model_name = legacy.pop("model", None)
    models: list[dict[str, Any]] = []
    if model_name:
        models = [{"name": model_name, **window}]

    name = legacy.pop("name", "openai")
    raw["providers"] = [{**legacy, "name": name, "models": models}]
    raw.setdefault("default_provider", name)
    return raw


def _dump(raw: dict[str, Any]) -> str:
    """TOML has no null, so absent means default. Pruning is what lets a table
    carry ``None`` in Python and still round-trip through the file."""
    return tomli_w.dumps(_prune(raw))


def _prune(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _prune(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_prune(item) for item in value]
    return value


def _read(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursive merge, with ``override`` winning on leaves."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = _merge(current, value)
        else:
            merged[key] = value
    return merged
