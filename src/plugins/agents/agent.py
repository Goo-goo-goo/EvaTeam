import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

import config
from plugins.context.manager import ContextManager


class SubagentConfig(BaseModel):
    enabled: bool = True
    max_children: int = config.runtime.MAX_CHILD_AGENTS
    max_concurrent: int = 3
    timeout_seconds: float = 600

class ChildState(BaseModel):
    status: Literal["idle", "running", "paused", "stopped"] = Field(..., description="The status of the agent")
    result: str | None = Field(None, description="The result of the agent")
    start_time: datetime | None = Field(None, description="The start time of the agent")
    end_time: datetime | None = Field(None, description="The end time of the agent")


class SubAgent:
    def __init__(self, context_manager: ContextManager):
        self.context_manager = context_manager
        self.id = str(uuid.uuid4())
        self.state = ChildState(status="idle")
