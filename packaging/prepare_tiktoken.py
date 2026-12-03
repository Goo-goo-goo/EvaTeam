"""Put the cl100k_base vocabulary where the packaged server can find it.

``tiktoken`` downloads the blob on first use and caches it under
``$TIKTOKEN_CACHE_DIR`` keyed by the SHA-1 of its URL. A packaged app must not
depend on that first-run network request, so the DMG carries the same file and
the Electron main process points the server at it.
"""

from __future__ import annotations

import hashlib
import tempfile
import urllib.request
from pathlib import Path

URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
EXPECTED_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
NAME = hashlib.sha1(URL.encode()).hexdigest()

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "dist" / "tiktoken-cache" / NAME


def valid(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == EXPECTED_SHA256


def main() -> int:
    if DEST.exists() and valid(DEST.read_bytes()):
        print(f"tiktoken cache ready: {DEST}")
        return 0

    candidates = [
        Path(tempfile.gettempdir()) / "data-gym-cache" / NAME,
        Path.home() / ".cache" / "tiktoken" / NAME,
    ]
    for candidate in candidates:
        try:
            data = candidate.read_bytes()
        except OSError:
            continue
        if valid(data):
            DEST.parent.mkdir(parents=True, exist_ok=True)
            DEST.write_bytes(data)
            print(f"tiktoken cache copied from {candidate}")
            return 0

    print("tiktoken cache missing locally; downloading…")
    try:
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
    except Exception as exc:  # noqa: BLE001 - report the URL and the cause
        raise SystemExit(
            f"Could not download {URL}: {exc}\n"
            "Run the app once online, or copy the cache file manually, then retry."
        ) from exc

    if not valid(data):
        raise SystemExit("Downloaded cl100k_base.tiktoken failed its SHA-256 check.")

    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_bytes(data)
    print(f"tiktoken cache written: {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
