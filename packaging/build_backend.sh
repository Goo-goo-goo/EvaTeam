#!/usr/bin/env bash
# Build the one-file Python bridge that the packaged Electron app spawns.
#
# Usage: packaging/build_backend.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> building evateam-server (PyInstaller, one-file)"
rm -rf "$ROOT/packaging/build"
mkdir -p "$ROOT/packaging/dist"

uv run pyinstaller \
  --noconfirm \
  --clean \
  --onefile \
  --name evateam-server \
  --paths "$ROOT/src" \
  --distpath "$ROOT/packaging/dist" \
  --workpath "$ROOT/packaging/build" \
  --specpath "$ROOT/packaging" \
  --hidden-import tiktoken_ext.openai_public \
  --collect-submodules tiktoken_ext \
  "$ROOT/src/main.py"

chmod +x "$ROOT/packaging/dist/evateam-server"

echo "==> preparing tiktoken vocabulary"
uv run python "$ROOT/packaging/prepare_tiktoken.py"

echo "==> backend ready"
ls -lh "$ROOT/packaging/dist/evateam-server"
