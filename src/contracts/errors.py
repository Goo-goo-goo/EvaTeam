"""Failure contracts shared by the loop, the providers and the tools.

Two distinct failure surfaces, deliberately kept apart:

* :class:`ProviderError` — the model call itself failed. The loop decides whether
  to retry or to end the turn with ``stop_reason="error"``.
* :class:`ToolError` — a tool implementation failed. It is *not* an exception the
  loop should propagate: it converts into a ``tool_result`` with ``is_error=True``
  so the model can see what went wrong and correct itself.
"""

from __future__ import annotations

from typing import Literal

from contracts.chat import ToolResultBlock

__all__ = ["ErrorKind", "ProviderError", "ToolError"]


type ErrorKind = Literal[
    "rate_limit",
    "auth",
    "context_overflow",
    "invalid_request",
    "timeout",
    "connection",
    "server",
    "unknown",
]

#: Kinds that a plain retry can plausibly fix.
_RETRYABLE_KINDS: frozenset[str] = frozenset(
    {"rate_limit", "timeout", "connection", "server"}
)


class ProviderError(Exception):
    """A normalized provider failure.

    ``retryable`` is derived from ``kind`` when not passed explicitly, so catch
    sites do not have to re-invent the retry policy.
    """

    kind: ErrorKind
    provider: str | None
    model: str | None
    status_code: int | None
    request_id: str | None
    retry_after: float | None
    retryable: bool

    def __init__(
        self,
        message: str,
        *,
        kind: ErrorKind = "unknown",
        provider: str | None = None,
        model: str | None = None,
        status_code: int | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.provider = provider
        self.model = model
        self.status_code = status_code
        self.request_id = request_id
        self.retry_after = retry_after
        self.retryable = kind in _RETRYABLE_KINDS if retryable is None else retryable

    def __str__(self) -> str:
        parts = [self.message, f"kind={self.kind}"]
        if self.provider is not None:
            parts.append(f"provider={self.provider}")
        if self.model is not None:
            parts.append(f"model={self.model}")
        if self.status_code is not None:
            parts.append(f"status={self.status_code}")
        if self.request_id is not None:
            parts.append(f"request_id={self.request_id}")
        if self.retryable:
            parts.append("retryable")
        return " | ".join(parts)


class ToolError(Exception):
    """Raised by a tool implementation; the loop turns it into an error result.

    ``tool_call_id`` is what ties the failure back to the model's request, so set
    it when the loop can (``as_result`` requires it).
    """

    tool_name: str | None
    tool_call_id: str | None
    retryable: bool

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        tool_call_id: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.tool_name = tool_name
        self.tool_call_id = tool_call_id
        self.retryable = retryable

    def __str__(self) -> str:
        parts = [self.message]
        if self.tool_name is not None:
            parts.append(f"tool={self.tool_name}")
        if self.retryable:
            parts.append("retryable")
        return " | ".join(parts)

    def as_result(self) -> ToolResultBlock:
        """Build the error result to feed back to the model."""
        if self.tool_call_id is None:
            raise ValueError("ToolError.as_result() requires tool_call_id to be set")
        return ToolResultBlock(
            tool_call_id=self.tool_call_id, content=str(self), is_error=True
        )
