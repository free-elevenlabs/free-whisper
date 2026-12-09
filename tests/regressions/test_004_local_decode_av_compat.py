"""Regression 004: local decode path must work with the installed av.

Bug: faster-whisper's decode_audio calls
``av.open(..., metadata_errors="ignore")``. PyAV 19 removed that
keyword, so with av 19 installed every local transcription failed
with ``TypeError: open() got an unexpected keyword argument
'metadata_errors'`` — the local provider was dead on arrival while
contract tests (which fake the model) stayed green.

Fix: the ``local`` extra pins ``av>=12,<19`` (metadata_errors exists
from av 12; av 19 dropped it).

Teeth: this test runs the real decode path on generated audio. With
av 19 installed it raises TypeError; with the pinned range it
returns samples. Skipped when the local extra is not installed; CI
installs the extra for this file.
"""

from __future__ import annotations

import importlib
import io
import struct
import wave

import pytest

pytest.importorskip("faster_whisper")
pytest.importorskip("av")


def _silent_wav(seconds: float = 0.25, rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = int(seconds * rate)
        wav.writeframes(struct.pack(f"<{frames}h", *([0] * frames)))
    return buffer.getvalue()


def test_decode_audio_accepts_installed_av() -> None:
    # Dynamic imports: pyright runs in CI before the local extra is
    # installed, so a static import would not resolve there. The
    # submodule is loaded relative to the top-level package (the
    # pattern src uses) because a dotted import_module string is
    # flagged as unresolvable when the extra is absent.
    faster_whisper = importlib.import_module("faster_whisper")
    audio_module = importlib.import_module(".audio", package=faster_whisper.__name__)

    audio = audio_module.decode_audio(io.BytesIO(_silent_wav()), sampling_rate=16000)
    assert len(audio) > 0
