"""The process entry point.

Parses arguments, builds the service state, binds the socket, and hands it to
uvicorn. The socket is bound here rather than inside uvicorn so the real port can
be printed before the server starts -- the desktop shell waits for that line
instead of polling a port it guessed.

Run it with ``python src/main.py``; ``src`` is on the path by virtue of being the
script's own directory.
"""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from service.schema import AppSettings
from service.server import build_state, create_app

__all__ = ["main", "parse"]


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="evateam-server",
        description="Serve the EvaTeam workbench API for one workspace.",
    )
    parser.add_argument("-w", "--workspace", default=".", help="workspace root")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="0 picks a free port")
    parser.add_argument("--token", default=None, help="required X-EvaTeam-Token")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)

    # Validated like every other input: a port outside 1..65535 fails here,
    # before anything is bound.
    try:
        settings = AppSettings(
            workspace=Path(args.workspace),
            token=args.token,
            host=args.host,
            port=args.port,
        )
    except ValidationError as exc:
        print(f"evateam-server: {exc}", file=sys.stderr)
        return 2

    state = build_state(settings)
    app = create_app(state)

    token_note = "token required" if state.settings.token else "no token (loopback dev)"
    print(
        f"evateam-server workspace={state.workspace.root} {token_note}",
        file=sys.stderr,
        flush=True,
    )

    # Bind first so an ephemeral port can be printed before uvicorn starts. The
    # desktop shell waits for this line instead of polling a guessed port.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((state.settings.host, state.settings.port))
        sock.listen(2048)
    except OSError as exc:
        print(
            f"evateam-server: cannot bind {state.settings.host}:"
            f"{state.settings.port}: {exc}",
            file=sys.stderr,
        )
        sock.close()
        return 2

    port = sock.getsockname()[1]
    print(f"EVATEAM_SERVER_READY http://{state.settings.host}:{port}", flush=True)

    config = uvicorn.Config(
        app,
        host=state.settings.host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
