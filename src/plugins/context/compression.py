from typing import Literal

from pydantic import BaseModel


class CompressionConfig(BaseModel):
    ratio: float = 0.8
    strategy: Literal["truncate", "summarize"] = "summarize"
    