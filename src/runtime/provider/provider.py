from abc import ABC, abstractmethod
from typing import Any, Literal, Self

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from contracts.chat import Usage
from contracts.errors import ProviderError


class CostConfig(BaseModel):
    """Prices for one model. Rates are per **token**, in ``currency``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_cost_per_token: float = Field(ge=0, default=0.0)
    output_cost_per_token: float = Field(ge=0, default=0.0)
    cache_read_cost_per_token: float | None = Field(default=None, ge=0)
    cache_write_cost_per_token: float | None = Field(default=None, ge=0)
    currency: str = "CNY"

    @model_validator(mode="after")
    def _check_cache_rates(self) -> Self:
        if (self.cache_read_cost_per_token is None) != (
            self.cache_write_cost_per_token is None
        ):
            raise ValueError("set both cache rates or neither")
        return self

    @classmethod
    def per_million(
        cls,
        input: float,
        output: float,
        *,
        cache_read: float | None = None,
        cache_write: float | None = None,
        currency: str = "CNY",
    ) -> Self:
        """Build from the per-1M-token prices providers actually quote."""
        scale = 1_000_000
        return cls(
            input_cost_per_token=input / scale,
            output_cost_per_token=output / scale,
            cache_read_cost_per_token=None
            if cache_read is None
            else cache_read / scale,
            cache_write_cost_per_token=None
            if cache_write is None
            else cache_write / scale,
            currency=currency,
        )

    def cost(self, usage: Usage) -> float:
        """Cost of one call. Cache tokens are already inside ``input_tokens``."""
        output = usage.output_tokens * self.output_cost_per_token
        if self.cache_read_cost_per_token is None:
            # No cache pricing: bill the full prompt side at the input rate.
            return usage.input_tokens * self.input_cost_per_token + output

        cached = usage.cache_read_tokens + usage.cache_write_tokens
        uncached = max(0, usage.input_tokens - cached)
        return (
            uncached * self.input_cost_per_token
            + usage.cache_read_tokens * self.cache_read_cost_per_token
            + usage.cache_write_tokens * self.cache_write_cost_per_token
            + output
        )


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    model_name: str
    cost: CostConfig
    support_vision: bool = False
    support_function_calling: bool = True
    max_output_tokens: int | None = 8192
    max_input_tokens: int | None = 2000000


class InferenceConfig(BaseModel):
    thinking_effort: Literal["low", "medium", "high", "max", "ultra"] = "high"


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str  # 适配器/日志/ProviderError.provider
    api_key: SecretStr  # 不再明文
    base_url: str | None = None  # None = 用 SDK 默认
    timeout: float = 60.0
    #: Attempts beyond the first, performed by the adapter. A retry is a
    #: transport concern -- same bytes, same model -- so it belongs next to
    #: the transport rather than in the loop above it.
    max_retries: int = 2
    extra_headers: dict[str, str] = Field(default_factory=dict)
    extra_body: dict[str, Any] = Field(default_factory=dict)
    models: list[ModelConfig] = Field(default_factory=list)
    #: Which model a call uses when it does not name one. A name, not an object:
    #: ``models`` is the only place a model is described, so nothing can drift.
    default_model: str | None = None

    def list_models(self) -> list[str]:
        return [model.model_name for model in self.models]
    
    def model(self, name: str | None = None) -> ModelConfig:
        """Named model, else the default, else the only one. LookupError if none."""
        wanted = name or self.default_model
        if wanted is None:
            if not self.models:
                raise LookupError(f"provider {self.name!r} has no model")
            return self.models[0]
        for candidate in self.models:
            if candidate.model_name == wanted:
                return candidate
        raise LookupError(f"provider {self.name!r} has no model {wanted!r}")

class BaseProvider(ABC):
    def __init__(self, config: ProviderConfig):
        self.config = config
        # A copy: the config is frozen and may be shared between sessions, so
        # ``add_model`` must not reach back into it.
        self.models: list[ModelConfig] = list(config.models)

    def add_model(self, model: ModelConfig):
        self.models.append(model)

    def auto_detect_models(self) -> list[str]:
        """Auto-detect models from provider"""
        api_key = self.config.api_key.get_secret_value()
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                response = client.get(
                    f"{self.config.base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                response.raise_for_status()
                data = response.json()
        except BaseException as e:
            raise ProviderError(
                f"Failed to auto-detect models: {e}", provider=self.config.name
            )
        return [model["id"] for model in data["data"]]

    @abstractmethod
    def chat(self, model: str, inference_config: InferenceConfig, *args, **kwargs):
        raise NotImplementedError
