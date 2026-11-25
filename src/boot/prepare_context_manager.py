"""Program start: turn configuration into the objects a session runs on.

Every service here is built by a function rather than created at import time.
Import-time construction would pin the process to one workspace and one model
the moment anything is imported, which makes a second session -- or a test --
impossible without editing code.
"""

from __future__ import annotations

import config
from plugins.context.default_manager import CompressionConfig, DefaultContextManager
from plugins.context.manager import ContextManager
from runtime.fs.workspace import Workspace


def build_compression() -> CompressionConfig:
    """The compaction settings named in :mod:`config.runtime`."""
    return CompressionConfig(
        threshold_ratio=config.runtime.COMPRESSION_THRESHOLD_RATIO,
        retain_ratio=config.runtime.COMPRESSION_RETAIN_RATIO,
        emergency_ratio=config.runtime.COMPRESSION_EMERGENCY_RATIO,
        keep_turns=config.runtime.COMPRESSION_KEEP_TURNS,
        prune_tokens=config.runtime.COMPRESSION_PRUNE_TOKENS,
        retries=config.runtime.COMPRESSION_RETRIES,
    )


def build_context_manager(
    workspace: Workspace,
    *,
    budget_tokens: int | None = None,
    compression: CompressionConfig | None = None,
    manager_type: str | None = None

) -> ContextManager:
    """Wire the context layer for one session.

    ``budget_tokens`` wins when the caller knows the model's window; otherwise
    :data:`config.runtime.CONTEXT_BUDGET_TOKENS` decides, and ``None`` there
    leaves compaction off.
    """
    if manager_type == "default" or not manager_type:
        return DefaultContextManager(
            workspace,
            compression=compression or build_compression(),
            budget_tokens=(
                budget_tokens
                if budget_tokens is not None
                else config.runtime.CONTEXT_BUDGET_TOKENS
            ),
        )
    else:
        raise ValueError(f"Invalid manager type: {manager_type}")
