"""Shared test fixtures: fake providers with scripted behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from free_whisper.catalog import catalog
from free_whisper.models import (
    Model,
    Segment,
    TranscriptionRequest,
    TranscriptionResult,
)
from free_whisper.providers.base import ProviderTransient
from free_whisper.quota import QuotaLedger
from free_whisper.router import Router


class FakeProvider:
    """In-memory provider; fails transiently for the first `fail_times` calls."""

    def __init__(
        self,
        name: str,
        configured: bool = True,
        fail_times: int = 0,
        duration: float = 12.0,
    ) -> None:
        self.name = name
        self._configured = configured
        self._fail_times = fail_times
        self._duration = duration
        self.calls = 0

    def is_configured(self) -> bool:
        return self._configured

    def config_hint(self) -> str:
        return f"set up {self.name}"

    def models(self) -> list[Model]:
        return [m for m in catalog() if m.provider == self.name]

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        self.calls += 1
        if self.calls <= self._fail_times:
            raise ProviderTransient(self.name, "scripted transient failure")
        return TranscriptionResult(
            text="hello world",
            segments=(Segment(start=0.0, end=self._duration, text="hello world"),),
            words=(),
            language=request.language or "en",
            duration_seconds=self._duration,
            provider=self.name,
            model_id=request.model.id,
            commercial_rights=request.model.commercial_rights,
            seconds_billed=self._duration,
            latency_ms=1.0,
        )

    async def health(self) -> tuple[bool, str]:
        return (self._configured, "fake")


@pytest.fixture()
def ledger(tmp_path: Path) -> QuotaLedger:
    return QuotaLedger(tmp_path / "quota.json")


@pytest.fixture()
def make_router(ledger: QuotaLedger):
    def _make(
        providers: list[FakeProvider],
        order: tuple[str, ...] = ("groq", "deepgram", "assemblyai", "local"),
    ) -> Router:
        return Router(list(providers), ledger, order)

    return _make


def make_wav(seconds: float = 1.0, sample_rate: int = 16000) -> bytes:
    """Minimal valid PCM WAV with `seconds` of silence."""
    import struct

    frames = int(seconds * sample_rate)
    data = b"\x00\x00" * frames
    byte_rate = sample_rate * 2
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(data))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, byte_rate, 2, 16)
        + b"data"
        + struct.pack("<I", len(data))
    )
    return header + data
