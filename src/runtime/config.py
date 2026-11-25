from pydantic import BaseModel, Field

from contracts.chat import ToolSpec
from provider.provider import InferenceConfig, ProviderConfig

from .fs.config import WorkspaceConfig
from .sandbox import SandboxPolicy
from .skills import Skill


class RuntimeConfig(BaseModel):
    # 主要给Lead Agent 使用
    """Runtime configuration for the session."""
    provider_config: ProviderConfig 
    inference_config: InferenceConfig = Field(default=InferenceConfig())
    available_tools: list[ToolSpec] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    workspace_config: WorkspaceConfig
    sandbox_policy: SandboxPolicy