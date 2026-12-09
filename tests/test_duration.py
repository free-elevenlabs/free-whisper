"""Duration probing and billed-seconds rules."""

from __future__ import annotations

from free_whisper.duration import billed_seconds, estimate_seconds
from tests.conftest import make_wav


def test_wav_duration_is_exact() -> None:
    assert abs(estimate_seconds(make_wav(2.5), "a.wav") - 2.5) < 0.01


def test_unknown_format_falls_back_conservatively() -> None:
    data = b"\x00" * 16000  # 16 KB at the 64 kbps fallback = 2 s
    assert estimate_seconds(data, "a.bin") == 2.0


def test_empty_input_is_zero() -> None:
    assert estimate_seconds(b"", "a.wav") == 0.0


def test_groq_minimum_billed_seconds() -> None:
    assert billed_seconds("groq", 3.0) == 10.0
    assert billed_seconds("groq", 42.0) == 42.0


def test_other_providers_bill_actual_seconds() -> None:
    assert billed_seconds("deepgram", 3.0) == 3.0
    assert billed_seconds("assemblyai", 3.0) == 3.0
