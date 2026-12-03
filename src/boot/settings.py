"""The shape of the config files, as types.

One model per TOML table. They exist so a typo is an error instead of a value
nothing reads: every model forbids unknown keys, so ``modle = "x"`` fails at
startup rather than silently leaving the default in place.

Nothing here touches a disk. Reading, creating, merging and writing the files is
:mod:`boot.boot_engine`'s job; these are the shapes it validates into and the
rest of the program depends on.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from runtime.sandbox import SandboxMode

__all__ = [
    "McpSection",
    "McpServer",
    "ModelSpec",
    "ProviderSection",
    "SandboxSection",
    "Settings",
    "SkillsSection",
    "ToolsSection",
]


class _Section(BaseModel):
    """A table of a config file. Unknown keys are refused, see the module doc."""

    model_config = ConfigDict(extra="forbid")


class ModelSpec(_Section):
    """One model a provider serves.

    The window belongs here, not to a global section: two models behind the same
    endpoint routinely hold different amounts, and pricing compaction against the
    wrong one is how a request overflows at 60% of its real limit.
    """

    name: str
    max_input_tokens: int | None = Field(
        default=128_000, description="None leaves compaction off."
    )
    max_output_tokens: int | None = 8192
    support_vision: bool = False
    support_function_calling: bool = True


class ProviderSection(_Section):
    """One endpoint and the models it serves."""

    name: str
    base_url: str | None = Field(
        default=None, description="None uses the SDK's own endpoint."
    )
    api_key: str = Field(
        default="", description="In the clear; EVATEAM_API_KEY overrides it."
    )
    models: list[ModelSpec] = Field(default_factory=list)
    default_model: str | None = Field(
        default=None, description="Falls back to the first model when unset."
    )


class ToolsSection(_Section):
    preset: str = Field(
        default="coding", description="basic | read_only | coding"
    )


class SandboxSection(_Section):
    mode: SandboxMode = "workspace-write"


class McpServer(_Section):
    """One MCP server, in the shape Claude Desktop and ``.mcp.json`` use."""

    name: str
    command: str | None = Field(default=None, description="stdio server.")
    args: list[str] = Field(default_factory=list)
    url: str | None = Field(default=None, description="HTTP server.")
    headers: dict[str, str] = Field(default_factory=dict)


class McpSection(_Section):
    servers: list[McpServer] = Field(default_factory=list)


class SkillsSection(_Section):
    paths: list[str] = Field(
        default_factory=list,
        description="Extra directories, on top of the .evateam/skills defaults.",
    )


class Settings(_Section):
    """One config file, and therefore also the merge of both.

    Every field has a default, so a file that sets one table is valid: the merge
    is a union of what the two files said, not a replacement.
    """

    default_provider: str | None = Field(
        default=None, description="Which entry of ``providers`` a run uses by default."
    )
    providers: list[ProviderSection] = Field(default_factory=list)
    tools: ToolsSection = Field(default_factory=ToolsSection)
    sandbox: SandboxSection = Field(default_factory=SandboxSection)
    #: Read and typed, not yet wired: nothing starts an MCP server today.
    mcp: McpSection = Field(default_factory=McpSection)
    skills: SkillsSection = Field(default_factory=SkillsSection)

    def provider(self, name: str | None = None) -> ProviderSection:
        """The named provider, the default, or the first one. LookupError if none."""
        wanted = name or self.default_provider
        if wanted is None:
            if not self.providers:
                raise LookupError("no provider is configured")
            return self.providers[0]
        for candidate in self.providers:
            if candidate.name == wanted:
                return candidate
        raise LookupError(f"no provider named {wanted!r}")

    def model_options(self) -> list[tuple[str, str]]:
        """Every ``(provider, model)`` pair, in configuration order."""
        return [
            (provider.name, spec.name)
            for provider in self.providers
            for spec in provider.models
        ]

    def model_spec(self, provider_name: str | None = None, model: str | None = None) -> ModelSpec:
        """The chosen model's spec, resolved through the provider's default."""
        provider = self.provider(provider_name)
        wanted = model or provider.default_model
        if wanted is None:
            if not provider.models:
                raise LookupError(f"provider {provider.name!r} has no model")
            return provider.models[0]
        for spec in provider.models:
            if spec.name == wanted:
                return spec
        raise LookupError(f"provider {provider.name!r} has no model {wanted!r}")
