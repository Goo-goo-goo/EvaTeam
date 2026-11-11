"""Type contracts shared by the agent loop, provider adapters and tools.

Import from the package root so the module layout stays free to move::

    from evateam.types import AssistantMessage, Message, ToolSpec, assemble

Submodules:

* ``chat`` — messages, content blocks, usage, stop reasons, tool declarations.
* ``stream`` — streaming events and the event-to-message assembler.
* ``errors`` — provider and tool failure contracts.
"""

from .chat import (
    AssistantMessage,
    ContentBlock,
    ImageBlock,
    ImageSource,
    Message,
    NamedToolChoice,
    StopReason,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolCallBlock,
    ToolChoice,
    ToolMessage,
    ToolResultBlock,
    ToolSpec,
    Usage,
    UserMessage,
)
from .errors import ErrorKind, ProviderError, ToolError
from .stream import (
    MessageStart,
    MessageStop,
    StreamError,
    StreamEvent,
    TextDelta,
    ThinkingDelta,
    ToolCallArgsDelta,
    ToolCallEnd,
    ToolCallStart,
    UsageDelta,
    assemble,
)

__all__ = [
    "AssistantMessage",
    "ContentBlock",
    "ErrorKind",
    "ImageBlock",
    "ImageSource",
    "Message",
    "MessageStart",
    "MessageStop",
    "NamedToolChoice",
    "ProviderError",
    "StopReason",
    "StreamError",
    "StreamEvent",
    "SystemMessage",
    "TextBlock",
    "TextDelta",
    "ThinkingBlock",
    "ThinkingDelta",
    "ToolCallArgsDelta",
    "ToolCallBlock",
    "ToolCallEnd",
    "ToolCallStart",
    "ToolChoice",
    "ToolError",
    "ToolMessage",
    "ToolResultBlock",
    "ToolSpec",
    "Usage",
    "UsageDelta",
    "UserMessage",
    "assemble",
]
