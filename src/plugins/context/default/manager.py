"""The default context manager: four parts, wired to the lifecycle.

It owns no policy of its own. Each method forwards to the part responsible for
that moment, which is what keeps the pieces replaceable: swap the compactor and
nothing else moves.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import override

from contracts.chat import AssistantMessage, ContentBlock, Message, ToolSpec
from plugins.context.manager import ContextManager
from plugins.tools.tool_hook import ToolHook
from tools.base import ToolSet
from runtime.fs.workspace import Workspace

from .compaction.budget import Budget, CompressionConfig
from .compaction.ladder import Compact
from .compaction.summarize import Summarizer
from .intake import InputIntake
from .prompt import PromptBuilder
from .retainer import RetainResults
from .store import DEFAULT_BUDGET, OutputStore

__all__ = ["DefaultContextManager"]


class DefaultContextManager(ContextManager):
    """One complete strategy: prompt, intake, compaction, tool retention."""

    def __init__(
        self,
        workspace: Workspace,
        *,
        budget_tokens: int | None = None,
        compression: CompressionConfig | None = None,
        tool_budget: int = DEFAULT_BUDGET,
        user_system_prompt: str | None = None,
        tools: "ToolSet | None" = None,
        timestamp: bool = True,
        measure: Callable[[list[Message]], int] | None = None,
    ) -> None:
        #: Where shortened tool output is written, shared by the retainer and the
        #: compactor so a result stored once is never stored again.
        self.store = OutputStore(workspace)

        # The set itself, not a list of declarations: what the prompt says the
        # model can call must be what the executor can actually run.
        self._prompt = PromptBuilder(
            workspace,
            tools=[] if tools is None else tools.specs(),
            user_prompt=user_system_prompt,
        )
        self._intake = InputIntake(workspace, timestamp=timestamp)
        self._compactor = Compact(
            Budget(budget_tokens, compression or CompressionConfig()), self.store
        )
        self._retainer = RetainResults(self.store, budget=tool_budget)
        #: How compaction prices the transcript. Injected rather than built here:
        #: the caller owns the :class:`~runtime.meter.TokenMeter`, because the
        #: caller is the one who sees each response's billed usage.
        self._measure = measure

    # -- lifecycle --------------------------------------------------------- #

    @override
    def bootstrap(self, transcript: list[Message]) -> list[Message]:
        return self._prompt.build(transcript)

    @override
    def ingestBatch(
        self, transcript: list[Message], content: list[ContentBlock]
    ) -> list[Message]:
        return self._intake.ingest(transcript, content)

    @override
    def afterTurn(
        self,
        transcript: list[Message],
        *,
        summarize: Summarizer | None = None,
        measure: Callable[[list[Message]], int] | None = None,
    ) -> list[Message]:
        return self._compactor.run(
            transcript,
            summarize=summarize,
            measure=measure or self._measure,
            before=self.beforeCompact,
        )

    @property
    @override
    def tool_hook(self) -> ToolHook:
        return self._retainer
