"""Provider-neutral message, block and tool contracts.

The agent loop never touches an SDK type. Provider adapters translate between
these models and their own wire format (OpenAI ``chat/completions``, Anthropic
``messages``, ...).

Design rules
------------
* Every block carries a ``type`` literal and every message a ``role`` literal, so
  unions resolve through ``Field(discriminator=...)`` instead of trying members
  in turn.
* Unknown fields are rejected: drift at the wire boundary fails loudly instead of
  being silently dropped.
* Tool arguments are kept parsed (``arguments: dict``). The original JSON text is
  retained in ``raw_arguments``, and a decode failure is recorded in
  ``parse_error`` so the loop can answer with an error tool result instead of
  calling the tool with garbage.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import Field

from contracts._base import ContractModel

__all__ = [
    "AssistantMessage",
    "ContentBlock",
    "ImageBlock",
    "ImageSource",
    "Message",
    "NamedToolChoice",
    "StopReason",
    "SystemMessage",
    "TextBlock",
    "ThinkingBlock",
    "ToolCallBlock",
    "ToolChoice",
    "ToolMessage",
    "ToolResultBlock",
    "ToolSpec",
    "Usage",
    "UserMessage",
]


# --------------------------------------------------------------------------- #
# Accounting
# --------------------------------------------------------------------------- #


class Usage(ContractModel):
    """Token accounting for one provider call.

    ``cache_read_tokens`` / ``cache_write_tokens`` are a breakdown of the prompt
    side, not an extra cost: providers already count cached prompt tokens inside
    ``input_tokens``, so they are never added again in :attr:`total_tokens`.
    """

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(
        default=0, ge=0, description="Prompt tokens served from the provider cache."
    )
    cache_write_tokens: int = Field(
        default=0, ge=0, description="Prompt tokens written to the provider cache."
    )
    reasoning_tokens: int = Field(
        default=0, ge=0, description="Subset of output_tokens spent on reasoning."
    )

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def __add__(self, other: Usage) -> Usage:
        """Accumulate usage across loop steps."""
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            reasoning_tokens=self.reasoning_tokens + other.reasoning_tokens,
        )


type StopReason = Literal[
    "end_turn",  # model finished on its own
    "max_tokens",  # hit the output budget, reply is truncated
    "tool_use",  # model wants one or more tools executed
    "stop_sequence",  # hit a caller-supplied stop string
    "content_filter",  # provider blocked the output
    "refusal",  # model declined
    "error",  # turn ended because of a provider/tool failure
]


# --------------------------------------------------------------------------- #
# Content blocks
# --------------------------------------------------------------------------- #


class TextBlock(ContractModel):
    type: Literal["text"] = "text"
    text: str


class ImageSource(ContractModel):
    """Where the bytes come from: a URL, inline base64, or a local path."""

    kind: Literal["url", "base64", "path"]
    value: str
    mime_type: str | None = Field(
        default=None, description="Required for base64 in most wire formats."
    )


class ImageBlock(ContractModel):
    type: Literal["image"] = "image"
    source: ImageSource
    detail: Literal["auto", "low", "high"] = Field(
        default="auto",
        description="Maps to OpenAI's image detail hint; ignored where unsupported.",
    )


class ThinkingBlock(ContractModel):
    """Reasoning content, kept separate from the visible answer."""

    type: Literal["thinking"] = "thinking"
    text: str
    signature: str | None = Field(
        default=None,
        description="Opaque provider token; echo it back when the provider requires it.",
    )


class ToolCallBlock(ContractModel):
    """A single tool invocation requested by the model.

    ``id`` is the provider-assigned call id and must be echoed back on the
    matching :class:`ToolResultBlock`.
    """

    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    raw_arguments: str | None = Field(
        default=None, description="Original JSON text, kept for replay and diagnostics."
    )
    parse_error: str | None = Field(
        default=None,
        description=(
            "Set when raw_arguments could not be decoded into arguments. The loop should "
            "answer with an error tool result rather than executing the tool."
        ),
    )


class ToolResultBlock(ContractModel):
    """What the loop feeds back for one :class:`ToolCallBlock`."""

    type: Literal["tool_result"] = "tool_result"
    tool_call_id: str
    content: str = Field(description="Tool output, already serialized to text.")
    is_error: bool = False


type ContentBlock = Annotated[
    TextBlock | ImageBlock | ThinkingBlock | ToolCallBlock | ToolResultBlock,
    Field(discriminator="type"),
]


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #


class _Message(ContractModel):
    id: str | None = None
    created_at: datetime | None = Field(
        default=None, description="Timezone-aware UTC timestamp; set when persisting."
    )
    content: list[ContentBlock]

    @classmethod
    def from_text(cls, text: str, **kwargs: Any) -> Self:
        """Shortcut for the common case of a single text block."""
        return cls(content=[TextBlock(text=text)], **kwargs)

    @property
    def text(self) -> str:
        """Concatenated text blocks; convenient for logs and UI, not for wire output."""
        return "".join(block.text for block in self.content if isinstance(block, TextBlock))


class SystemMessage(_Message):
    role: Literal["system"] = "system"


class UserMessage(_Message):
    role: Literal["user"] = "user"


class AssistantMessage(_Message):
    """The model's turn: content, why it stopped, and what it cost."""

    role: Literal["assistant"] = "assistant"
    stop_reason: StopReason | None = Field(default=None, description="Unset while streaming.")
    usage: Usage | None = None
    model: str | None = None

    @property
    def tool_calls(self) -> list[ToolCallBlock]:
        return [block for block in self.content if isinstance(block, ToolCallBlock)]

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class ToolMessage(_Message):
    """Results for the preceding assistant turn; one message may carry several."""

    role: Literal["tool"] = "tool"

    @classmethod
    def from_result(
        cls, tool_call_id: str, content: str, *, is_error: bool = False, **kwargs: Any
    ) -> Self:
        return cls(
            content=[
                ToolResultBlock(tool_call_id=tool_call_id, content=content, is_error=is_error)
            ],
            **kwargs,
        )


type Message = Annotated[
    SystemMessage | UserMessage | AssistantMessage | ToolMessage,
    Field(discriminator="role"),
]


# --------------------------------------------------------------------------- #
# Tool declarations
# --------------------------------------------------------------------------- #


class ToolSpec(ContractModel):
    """A tool the model is allowed to call."""

    name: str
    description: str
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema object (type/properties/required) for the arguments.",
    )
    strict: bool = Field(
        default=False,
        description="Ask the provider to enforce the schema when it supports it.",
    )


class NamedToolChoice(ContractModel):
    """Force one specific tool."""

    type: Literal["tool"] = "tool"
    name: str


type ToolChoice = Literal["auto", "none", "required"] | NamedToolChoice
