from pydantic import BaseModel, Field

import config
from runtime.provider.provider import InferenceConfig, ProviderConfig

from .fs.config import WorkspaceConfig
from .sandbox import SandboxPolicy
from .skills import Skill


class RuntimeConfig(BaseModel):
    # 主要给Lead Agent 使用
    """Runtime configuration for the session."""
    #: Which preset the session runs with -- a name, not a list of specs.
    #: Specs are what a preset *produces*; storing them would let a session claim
    #: tools that have no handler behind them.
    tools: str = "basic"
    workspace_config: WorkspaceConfig
    sandbox_policy: SandboxPolicy
    max_rounds: int = config.runtime.MAX_ROUNDS


class RoundRuntimeConfig(BaseModel):

    provider_config: ProviderConfig 
    inference_config: InferenceConfig = Field(default=InferenceConfig())
    skills: list[Skill] = Field(default_factory=list)
    # TODO: 这里后续要加入mcp 相关的内容