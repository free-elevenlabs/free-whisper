"""Example: transcribe a file and print timed segments.

Run: uv run python examples/transcribe.py path/to/audio.mp3
Needs a provider key (GROQ_API_KEY etc.) or the local extra installed.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from free_whisper.app import build_router
from free_whisper.config import Settings
from free_whisper.subtitles import format_srt


async def main() -> None:
    if len(sys.argv) < 2:
        print("usage: transcribe.py <audio-file>")
        raise SystemExit(2)
    path = Path(sys.argv[1])
    router = build_router(Settings.from_env())
    result = await router.transcribe(path.read_bytes(), path.name)
    print(f"provider={result.provider} model={result.model_id} "
          f"rights={result.commercial_rights.value}")
    print(result.text)
    print("\n--- SRT ---\n")
    print(format_srt(result.segments))


if __name__ == "__main__":
    asyncio.run(main())
