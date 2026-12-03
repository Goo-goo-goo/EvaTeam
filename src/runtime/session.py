"""Session state for the agent loop.

The wire contracts live in :mod:`src.types`; this module adds the mutable
bookkeeping around them. A :class:`Round` is **one iteration of the loop**: the
transcript and tool declarations go out to the provider, one assistant turn
comes back, and the tool calls it asked for are executed.

Lifecycle::

    round_ = Round.start(transcript, tools=[weather], index=0)
    round_.response = await provider.complete(round_)   # may raise ProviderError
    round_.record_results(ToolMessage.from_result(call.id, "21C"))
    round_.finish()
    transcript.extend(round_.to_messages())

Invariants enforced here (not on the wire):

* every tool result answers a call this round actually made, at most once;
* a round cannot hold both a response and an error;
* ``finished_at`` never precedes ``started_at``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from contracts.chat import (
    AssistantMessage,
    Message,
    StopReason,
    ToolCallBlock,
    ToolChoice,
    ToolMessage,
    ToolResultBlock,
    ToolSpec,
    Usage,
)
from contracts.errors import ProviderError
from runtime.provider.provider import InferenceConfig, ModelConfig, ProviderConfig

__all__ = ["Round", "RoundStatus", "Session"]


type RoundStatus = Literal[
    "pending",  # the provider call has not produced a turn yet
    "completed",  # a response was recorded; tool calls may still be unanswered
    "failed",  # the provider call raised
]


class Round(BaseModel):
    """One iteration of the agent loop.

    ``messages`` is the *snapshot sent to the provider for this round*, not the
    session's running transcript: keeping it here makes a round replayable on its
    own and keeps later mutation of the transcript from rewriting history.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        arbitrary_types_allowed=True,
    )

    index: int = Field(
        default=0,
        ge=0,
        description="0-based position of this round within its session.",
    )

    # -- request ----------------------------------------------------------- #
    messages: list[Message] = Field(
        description="Conversation snapshot handed to the provider for this round."
    )
    tools: list[ToolSpec] = Field(
        default_factory=list, description="Tools the model may call in this round."
    )
    tool_choice: ToolChoice = "auto"

    # -- outcome ----------------------------------------------------------- #
    response: AssistantMessage | None = Field(
        default=None,
        description="The assistant turn; unset until the provider call returns.",
    )
    tool_results: list[ToolResultBlock] = Field(
        default_factory=list,
        description="Results of this round's tool calls, one per call id.",
    )
    error: ProviderError | None = Field(
        default=None,
        description=(
            "The normalized provider failure. Runtime-only: it holds an exception "
            "instance and is not JSON-serializable."
        ),
    )
    started_at: datetime | None = Field(
        default=None, description="Timezone-aware UTC timestamp, set by start()."
    )
    finished_at: datetime | None = Field(
        default=None, description="Timezone-aware UTC timestamp, set by finish()."
    )

    # -- provider config --------------------------------------------------- #
    use_provider_config: ProviderConfig | None = Field(
        default=None, description="Provider configuration for this round."
    )
    use_model_config: ModelConfig | None = Field(
        default=None, description="Model configuration for this round."
    )
    use_inference_config: InferenceConfig | None = Field(
        default=None, description="Inference configuration for this round."
    )

    # -- validators -------------------------------------------------------- #

    @model_validator(mode="after")
    def _check_invariants(self) -> Self:
        names = [tool.name for tool in self.tools]
        duplicated = sorted({name for name in names if names.count(name) > 1})
        if duplicated:
            raise ValueError(f"duplicate tool names: {duplicated}")

        if self.response is not None and self.error is not None:
            raise ValueError("a round cannot hold both a response and an error")

        calls = self.response.tool_calls if self.response is not None else []
        call_ids = [call.id for call in calls]
        if len(set(call_ids)) != len(call_ids):
            raise ValueError("response contains duplicate tool_call ids")

        result_ids = [result.tool_call_id for result in self.tool_results]
        if len(set(result_ids)) != len(result_ids):
            raise ValueError("duplicate tool results for the same tool_call id")
        unknown = sorted(set(result_ids) - set(call_ids))
        if unknown:
            raise ValueError(f"tool results for unknown tool_call ids: {unknown}")

        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError("finished_at is before started_at")

        return self

    # -- lifecycle --------------------------------------------------------- #

    @classmethod
    def start(
        cls,
        messages: list[Message],
        *,
        index: int = 0,
        tools: list[ToolSpec] | None = None,
        tool_choice: ToolChoice = "auto",
        use_provider_config: ProviderConfig | None = None,
        use_model_config: ModelConfig | None = None,
        use_inference_config: InferenceConfig | None = None,
    ) -> Round:
        """Open a round and stamp ``started_at``."""
        return cls(
            index=index,
            messages=messages,
            tools=tools or [],
            tool_choice=tool_choice,
            use_provider_config=use_provider_config,
            use_model_config=use_model_config,
            use_inference_config=use_inference_config,
            started_at=datetime.now(UTC),
        )

    def finish(self) -> Self:
        """Stamp the round as over; call once the response (or error) is recorded."""
        self.finished_at = datetime.now(UTC)
        if self.response is not None and self.response.created_at is None:
            # The response was assembled from a stream, which carries no wall
            # clock. Stamp it here so a replay shows the same time the live
            # conversation did.
            self.response.created_at = self.finished_at
        return self

    def record_results(self, message: ToolMessage) -> None:
        """Append the results carried by ``message`` to this round.

        Raises ``ValueError`` (via assignment validation) when a result does not
        answer a call made by this round or answers it twice.
        """
        results = [
            block for block in message.content if isinstance(block, ToolResultBlock)
        ]
        self.tool_results = [*self.tool_results, *results]

    # -- derived views ----------------------------------------------------- #

    @property
    def status(self) -> RoundStatus:
        if self.error is not None:
            return "failed"
        if self.response is None:
            return "pending"
        return "completed"

    @property
    def tool_calls(self) -> list[ToolCallBlock]:
        return self.response.tool_calls if self.response is not None else []

    @property
    def pending_tool_calls(self) -> list[ToolCallBlock]:
        """Calls the loop still has to execute before the next round."""
        answered = {result.tool_call_id for result in self.tool_results}
        return [call for call in self.tool_calls if call.id not in answered]

    @property
    def stop_reason(self) -> StopReason | None:
        return self.response.stop_reason if self.response is not None else None

    @property
    def usage(self) -> Usage:
        """Tokens billed for this round; zero when the provider reported none."""
        if self.response is None or self.response.usage is None:
            return Usage()
        return self.response.usage

    def to_messages(self) -> list[Message]:
        """The transcript delta this round contributes, in conversation order.

        The assistant turn (when present), followed by a single tool message
        carrying every recorded result — one message may hold several results.
        """
        delta: list[Message] = []
        if self.response is not None:
            delta.append(self.response)
        if self.tool_results:
            delta.append(ToolMessage(content=list(self.tool_results)))
        return delta

    def to_record(self) -> dict[str, Any]:
        """The log line this round contributes.

        Only the delta, never ``messages``: the snapshot grows with every round,
        so writing it each time would make the log quadratic in the length of the
        conversation. ``ProviderError`` is reduced to its message -- the instance
        is not serializable, and what a reader needs is what went wrong.
        """
        started = self.started_at.isoformat() if self.started_at else None
        finished = self.finished_at.isoformat() if self.finished_at else None
        return {
            "index": self.index,
            "messages": [_dump(message) for message in self.to_messages()],
            "started_at": started,
            "finished_at": finished,
            "stop_reason": self.stop_reason,
            "usage": self.usage.model_dump(mode="json"),
            "error": None if self.error is None else str(self.error.message),
        }

    
class Session(BaseModel):
    """One conversation: what it is working on, and what has been said.

    Pure data -- ``model_dump_json()`` round-trips. Anything that cannot survive
    that trip stays out: the live ``Workspace``, the ``ToolSet`` (it holds
    handlers), and the ``ToolHook`` are built by the assembly layer from
    the fields below.

    ``tools`` names a preset, not a set. :func:`~src.tools.build_toolset` turns
    it into handlers; storing the set itself would store callables.

    Credentials are the one thing this model cannot carry: ``ProviderConfig``
    holds an ``api_key`` that serializes as ``**********``, so a restored session
    needs the key supplied from wherever it is kept.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(default_factory=lambda: uuid4().hex)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime | None = None
    status: Literal["idle", "running", "failed"] = "idle"
    transcript: list[Message] = Field(default_factory=list)


def _dump(message: Message) -> dict[str, Any]:
    """One message as it is written to the log.

    ``model_dump`` on the instance itself, not through the ``Message`` union, so
    every variant's own fields survive the round trip.
    """
    return message.model_dump(mode="json")
