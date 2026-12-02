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

from runtime.config import RoundRuntimeConfig, RuntimeConfig
from runtime.fs.config import DEFAULT_IGNORE, WorkspaceConfig
from runtime.provider.provider import (
    CostConfig,
    InferenceConfig,
    ModelConfig,
    ProviderConfig,
)
from runtime.sandbox import SandboxPolicy

__all__ = ["BootEngine", "WorkSpaceBootEngine", "load_runtime_config"]


USER_TEMPLATE = """\
# EvaTeam user settings. Applies to every workspace.

[provider]
name = "deepseek"
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
# Readable by you alone (mode 0600). EVATEAM_API_KEY overrides it.
api_key = ""

[model]
# The window compaction budgets against. Leave empty to disable compaction.
max_input_tokens = 128000
max_output_tokens = 8192
"""


WORKSPACE_TEMPLATE = """\
# EvaTeam settings for this workspace. Overrides the user file.

[tools]
# basic = read/write; coding = read/write/edit/bash
preset = "coding"

[sandbox]
# read-only | workspace-write | full-access
mode = "workspace-write"

# Uncomment to use a different model here than elsewhere.
# [provider]
# model = "deepseek-reasoner"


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
    """Read both files and build the two configs a session runs on."""
    workspace_dir = Path(workspace_dir).expanduser().resolve()
    user = BootEngine(home).load()
    project = WorkSpaceBootEngine(workspace_dir).load()
    merged = _merge(user, project)

    provider = merged.get("provider", {})
    model = merged.get("model", {})
    sandbox = merged.get("sandbox", {})
    tools = merged.get("tools", {})

    root = workspace_dir
    policy = SandboxPolicy(root=root, mode=sandbox.get("mode", "workspace-write"))
    workspace_config = WorkspaceConfig(root=root, ignore=list(DEFAULT_IGNORE))

    provider_config = ProviderConfig(
        name=provider.get("name", "openai"),
        # The environment wins so a CI job can inject a key without touching a
        # file a person owns.
        api_key=os.environ.get("EVATEAM_API_KEY") or provider.get("api_key") or "",
        base_url=provider.get("base_url") or None,
        models=[
            ModelConfig(
                model_name=provider.get("model", "gpt-4o"),
                cost=CostConfig(),
                max_input_tokens=model.get("max_input_tokens"),
                max_output_tokens=model.get("max_output_tokens"),
            )
        ],
        default_model=provider.get("model", "gpt-4o"),
    )

    runtime = RuntimeConfig(
        tools=tools.get("preset", "coding"),
        workspace_config=workspace_config,
        sandbox_policy=policy,
    )
    round_runtime = RoundRuntimeConfig(
        provider_config=provider_config,
        inference_config=InferenceConfig(),
    )
    return runtime, round_runtime


# -- helpers ---------------------------------------------------------------- #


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
