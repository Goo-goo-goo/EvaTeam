from __future__ import annotations

import json
import uuid
from collections.abc import Callable

from ag_ui.core import (
    BaseEvent,
    ReasoningEndEvent,
    ReasoningMessageContentEvent,
    ReasoningMessageEndEvent,
    ReasoningMessageStartEvent,
    ReasoningStartEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StepFinishedEvent,
    StateSnapshotEvent,
    StepStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from boot.prepare_context_manager import build_context_manager
from contracts.chat import (
    Message,
    SystemMessage,
    ToolCallBlock,
    ToolMessage,
    ToolResultBlock,
)
from plugins.context.manager import ContextManager
from runtime import RoundRuntimeConfig, RuntimeConfig
from runtime.fs.local import LocalWorkspace
from runtime.meter import TokenMeter
from runtime.provider.openai import OpenAIProvider
from runtime.session import Round
from runtime.shell.runner import build_runner
from tools import ToolContext, build_toolset

from .tool_excutor import ToolExecutor


__all__ = ["LoopEngine", "LoopError"]


#: Where a turn's events go. AG-UI's shape, so a UI can consume the loop directly
#: and a later OpenTelemetry layer can subscribe to the same stream.
type Emit = Callable[[BaseEvent], None]


class LoopError(RuntimeError):
    """A turn could not be brought to an end."""


class LoopEngine:
    def __init__(
        self,
        runtime_config: RuntimeConfig,
        *,
        emit: Emit | None = None,
        on_round: Callable[[Round], None] | None = None,
        on_compact: Callable[[list[Message]], None] | None = None,
    ) -> None:
        self.runtime_config = runtime_config
        #: Called for every event a turn produces. ``None`` runs silently, which
        #: is what a script wants; a UI passes its transport's ``send``.
        self._emit = emit or (lambda event: None)
        #: Durable-log seams. The engine owns no storage: the caller that wanted
        #: a log receives each completed round (its transcript delta) and the
        #: transcript that replaced history after a compaction.
        self._on_round = on_round or (lambda round_: None)
        self._on_compact = on_compact or (lambda transcript: None)

        self._initialize()
        self.current_model = None
        self.current_provider_config = None
        self.history_transcript = []

    def _initialize(self) -> None:
        self.session_id = str(uuid.uuid4())
        self.workspace = LocalWorkspace(
            self.runtime_config.workspace_config,
            policy=self.runtime_config.sandbox_policy,
        )
        # One meter per session: it anchors on the usage a response reports, so
        # reusing one across sessions would price a transcript that was never
        # sent.
        self.meter = TokenMeter()

        # One ToolSet for both halves: what the prompt says the model can call
        # and what the executor can actually run are the same object, so they
        # cannot drift apart.
        self.tools = build_toolset(
            self.runtime_config.tools,
            ToolContext(
                workspace=self.workspace,
                runner=build_runner(self.runtime_config.sandbox_policy),
            ),
        )
        self._budget = None

    def _initialize_round_runtime(self, config: RoundRuntimeConfig) -> None:
        self.current_model = config.provider_config.model()
        self.current_provider_config = config.provider_config
        self.current_inference_config = config.inference_config
        self.current_skills = config.skills

        # The compaction budget is the model's window, so a different model means
        # a different context manager. Rebuilding is cheap -- it holds no
        # connections, only policy -- and doing it here keeps construction from
        # having to guess a window it does not know yet.
        budget = self.current_model.max_input_tokens
        if budget != self._budget:
            self._budget = budget
            self.context_manager: ContextManager = build_context_manager(
                self.workspace,
                budget_tokens=budget,
                tools=self.tools,
                measure=self.meter.measure,
            )
            self.tool_executor = ToolExecutor(self.tools, self.context_manager.tool_hook)

    def restore(
        self, transcript: list[Message], config: RoundRuntimeConfig
    ) -> None:
        """Continue a stored conversation.

        The system prompt is not part of the stored log -- it is rebuilt from the
        current workspace and tool set -- so a transcript that starts at the
        first user message gets one prepended here. A transcript that already
        carries a system message keeps the prompt it was created with, the same
        rule :class:`~plugins.context.default.prompt.PromptBuilder` applies.
        """
        self._initialize_round_runtime(config)
        if transcript and not any(
            isinstance(message, SystemMessage) for message in transcript
        ):
            transcript = [*self.context_manager.bootstrap([]), *transcript]
        self.history_transcript = list(transcript)
        # Nothing in this process has been billed for the restored prefix yet.
        self.meter.reset()

    @property
    def provider(self) -> OpenAIProvider:
        """The adapter for the current round's provider config.

        Built on first use and rebuilt when the round names a different provider,
        so a turn can switch endpoints without the engine holding a stale client.
        """
        config = self.current_provider_config
        if self._provider is None or self._provider.config != config:
            self._provider = OpenAIProvider(config)
        return self._provider

    _provider: OpenAIProvider | None = None

    async def single_turn(
        self, user_input: list[Message], config: RoundRuntimeConfig
    ) -> None:
        """Run one user turn to completion.

        Returns nothing: the conversation lives in ``history_transcript``, which
        is replaced -- never edited -- so a caller holding the old list keeps
        seeing what it held. What happened is reported as AG-UI events.

        One turn is one *run*; each model call inside it is a *step*. Text and
        tool calls are emitted whole rather than as deltas: the provider returns
        a complete message, so there is nothing to stream yet.
        """
        self._initialize_round_runtime(config)

        run_id = uuid.uuid4().hex
        self._emit(RunStartedEvent(thread_id=self.session_id, run_id=run_id))

        try:
            if not self.history_transcript:
                self.history_transcript = self.context_manager.bootstrap(
                    self.history_transcript
                )

            blocks = [block for message in user_input for block in message.content]
            self.history_transcript = self.context_manager.ingestBatch(
                self.history_transcript, blocks
            )

            for index in range(self.runtime_config.max_rounds):
                self._emit(StepStartedEvent(step_name=f"round-{index}"))
                round_ = await self._round(run_id, index)
                self._emit(StepFinishedEvent(step_name=f"round-{index}"))

                if not round_.tool_calls:
                    self._emit(
                        RunFinishedEvent(thread_id=self.session_id, run_id=run_id)
                    )
                    return

            raise LoopError(
                f"turn did not finish within {self.runtime_config.max_rounds} rounds "
                f"({len(self.history_transcript)} messages)"
            )
        except Exception as exc:
            self._emit(RunErrorEvent(message=str(exc), code=type(exc).__name__))
            raise

    def _emit_state(
        self, calls: list[ToolCallBlock], results: list[ToolResultBlock]
    ) -> None:
        """Publish the plan as agent state, when a call changed it.

        The list is read from the call's own arguments rather than from the
        rendered result: the arguments are what the model wrote, the result is
        that list formatted for reading. A call that failed changed nothing, so
        its arguments are not a new state.

        ``todo`` is the one tool whose arguments are worth mirroring. Naming it
        here rather than teaching every tool to publish state keeps the coupling
        to one string in one place.
        """
        failed = {result.tool_call_id for result in results if result.is_error}
        for call in calls:
            if call.name != "todo" or call.id in failed or call.parse_error:
                continue
            todos = call.arguments.get("todos")
            if isinstance(todos, list):
                self._emit(StateSnapshotEvent(snapshot={"todos": todos}))

    async def _round(self, run_id: str, index: int) -> Round:
        """One model call and, when it asks for them, its tools."""
        # ① compact before sending, so what is measured is what is sent.
        compacted = self.context_manager.afterTurn(self.history_transcript)
        if compacted is not self.history_transcript:
            # The anchor described history that no longer exists.
            self.meter.reset()
            self.history_transcript = compacted
            self._on_compact(compacted)

        round_ = Round.start(
            self.history_transcript,
            index=index,
            tools=self.tools.specs(),
        )

        # ② ask. Retries live in the provider: same bytes, same model.
        # Text is announced as it arrives; the message only opens once there is
        # something to put in it, so a tool-only turn emits no empty message.
        message_id = f"{run_id}-{index}"
        opened = False
        thinking = False

        def on_delta(text: str) -> None:
            nonlocal opened
            if not opened:
                opened = True
                self._emit(
                    TextMessageStartEvent(message_id=message_id, role="assistant")
                )
            self._emit(TextMessageContentEvent(message_id=message_id, delta=text))

        def on_reasoning(text: str) -> None:
            """Report the model's thinking as its own stream.

            A separate AG-UI reasoning run keeps it out of the answer: the UI can
            fold it away, and a later reader can tell what was said from what was
            thought.
            """
            nonlocal thinking
            if not thinking:
                thinking = True
                self._emit(ReasoningStartEvent(message_id=message_id))
                self._emit(
                    ReasoningMessageStartEvent(message_id=message_id, role="reasoning")
                )
            self._emit(
                ReasoningMessageContentEvent(message_id=message_id, delta=text)
            )

        round_.response = await self.provider.chat(
            self.current_model.model_name,
            self.current_inference_config,
            messages=round_.messages,
            tools=round_.tools,
            tool_choice=round_.tool_choice,
            on_delta=on_delta,
            on_reasoning=on_reasoning,
        )
        if thinking:
            self._emit(ReasoningMessageEndEvent(message_id=message_id))
            self._emit(ReasoningEndEvent(message_id=message_id))
        if opened:
            self._emit(TextMessageEndEvent(message_id=message_id))
        self.meter.observe(round_.response.usage, len(round_.messages))

        # ③ every call at once; a failure becomes a result, not an exception.
        results = []
        if round_.tool_calls:
            for call in round_.tool_calls:
                self._emit(
                    ToolCallStartEvent(
                        tool_call_id=call.id, tool_call_name=call.name
                    )
                )
                self._emit(
                    ToolCallArgsEvent(
                        tool_call_id=call.id,
                        delta=call.raw_arguments
                        or json.dumps(call.arguments, ensure_ascii=False),
                    )
                )
                self._emit(ToolCallEndEvent(tool_call_id=call.id))

            results = await self.tool_executor.execute(round_.tool_calls)
            round_.record_results(ToolMessage(content=results))

            for result in results:
                self._emit(
                    ToolCallResultEvent(
                        message_id=f"{run_id}-{index}-tool",
                        tool_call_id=result.tool_call_id,
                        content=result.content,
                        role="tool",
                        # Not part of AG-UI's contract, but the wire event has a
                        # place for it and the UI needs it to colour a failed
                        # result without guessing from the text.
                        raw_event={"isError": result.is_error},
                    )
                )

            self._emit_state(round_.tool_calls, results)

        round_.finish()

        # ④ what this round produced becomes the next request's past.
        self.history_transcript = [*self.history_transcript, *round_.to_messages()]
        self._on_round(round_)
        return round_
