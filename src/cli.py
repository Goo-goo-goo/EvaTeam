"""The terminal entry point.

Reads the config files, builds one engine, and turns each line you type into one
turn. Everything a turn produces arrives as an AG-UI event, and the printer below
is the only protocol-aware code in the process: the engine never writes to a
terminal.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from ag_ui.core import (
    BaseEvent,
    RunErrorEvent,
    RunFinishedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from boot.boot_engine import load_runtime_config
from contracts.chat import UserMessage
from loop.loop_engine import LoopEngine
from runtime.config import RoundRuntimeConfig, RuntimeConfig
from runtime.provider.provider import SecretStr

__all__ = ["main"]

_TOOL_PREVIEW = 72
_RESULT_PREVIEW = 300


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)

    runtime, round_runtime = load_runtime_config(args.workspace)
    runtime, round_runtime = _apply(runtime, round_runtime, args)

    engine = LoopEngine(runtime, emit=Printer())
    _banner(engine, runtime, round_runtime)

    try:
        asyncio.run(Printer.run(engine, round_runtime))
    except KeyboardInterrupt:
        print()
    return 0


# -- arguments -------------------------------------------------------------- #


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="evateam",
        description="Talk to an agent working in one workspace.",
    )
    parser.add_argument(
        "-w", "--workspace", default=".", metavar="PATH", help="workspace root"
    )
    parser.add_argument("--model", help="override the configured model")
    parser.add_argument("--base-url", help="override the provider endpoint")
    parser.add_argument("--api-key", help="override the stored key")
    parser.add_argument("--tools", help="override the tool preset")
    return parser.parse_args(argv)


def _apply(
    runtime: RuntimeConfig,
    round_runtime: RoundRuntimeConfig,
    args: argparse.Namespace,
) -> tuple[RuntimeConfig, RoundRuntimeConfig]:
    """Layer the command line over whatever the files said."""
    if args.tools:
        runtime = runtime.model_copy(update={"tools": args.tools})

    provider = round_runtime.provider_config
    if args.model:
        # One model in the list, and it is the default: renaming the model a
        # session was configured with belongs to whoever asked for the override.
        model = provider.model().model_copy(update={"model_name": args.model})
        provider = provider.model_copy(
            update={"models": [model], "default_model": args.model}
        )
    if args.base_url:
        provider = provider.model_copy(update={"base_url": args.base_url})
    if args.api_key:
        provider = provider.model_copy(update={"api_key": SecretStr(args.api_key)})

    return runtime, round_runtime.model_copy(update={"provider_config": provider})


def _banner(
    engine: LoopEngine, runtime: RuntimeConfig, round_runtime: RoundRuntimeConfig
) -> None:
    provider = round_runtime.provider_config
    model = provider.model()
    print(f"evateam  {engine.workspace.root}")
    print(f"         model={model.model_name}  tools={runtime.tools}")
    print("         Ctrl-C 取消当轮，Ctrl-D 退出\n")


# -- printing --------------------------------------------------------------- #


class Printer:
    """Turns AG-UI events into terminal output."""

    def __init__(self) -> None:
        self._typing = False
        self._tools = 0

    def __call__(self, event: BaseEvent) -> None:
        if isinstance(event, TextMessageStartEvent):
            self._typing = False
        elif isinstance(event, TextMessageContentEvent):
            if self._typing:
                print()
                self._typing = False
            print(event.delta, end="", flush=True)
        elif isinstance(event, TextMessageEndEvent):
            print()
        elif isinstance(event, ToolCallStartEvent):
            self._tools = 0
            print(f"  ⚙ {event.tool_call_name}", end="")
        elif isinstance(event, ToolCallArgsEvent):
            self._tools += 1
            if self._tools == 2:  # the last fragment: show what was called
                print(f" {_brief(event.delta)}", end="")
        elif isinstance(event, ToolCallResultEvent):
            print(f"\n    ← {_brief(str(event.content), _RESULT_PREVIEW)}")
        elif isinstance(event, RunErrorEvent):
            print(f"  ✗ {event.message}")
        elif isinstance(event, RunFinishedEvent):
            self._typing = False

    @staticmethod
    async def run(engine: LoopEngine, config: RoundRuntimeConfig) -> None:
        """Read a line, run a turn, repeat. Ends on Ctrl-D."""
        while True:
            try:
                line = await asyncio.to_thread(input, "\n> ")
            except EOFError:
                print()
                return

            line = line.strip()
            if not line:
                continue
            if line in ("/quit", "/exit"):
                return

            try:
                await engine.single_turn([UserMessage.from_text(line)], config)
            except asyncio.CancelledError:
                print("\n  (已取消)")
            except Exception as exc:
                print(f"  ✗ {type(exc).__name__}: {exc}")


def _brief(text: str, limit: int = _TOOL_PREVIEW) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else f"{flat[: limit - 1]}…"


if __name__ == "__main__":
    sys.exit(main())
