"""Shared Pydantic base for the contract models in this package."""

from pydantic import BaseModel, ConfigDict

__all__ = ["ContractModel"]


class ContractModel(BaseModel):
    """Rejects unknown fields so wire drift fails loudly instead of being dropped."""

    model_config = ConfigDict(extra="forbid")
