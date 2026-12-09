"""Groq hosted Whisper provider (free plan, BYOK).

Groq's transcription endpoint is OpenAI-compatible. The free plan allows
28,800 audio seconds/day at 20 requests/minute with a 25 MB file cap and
a 10-second minimum counted per request (verified 2026-12-09 against
Groq's rate-limit documentation). The quota ledger enforces the daily
cap locally; a 429 from Groq fails over to the next provider.
"""

from __future__ import annotations

import time
from typing import Any, cast

import httpx

from free_whisper.catalog import GROQ_MAX_FILE_BYTES, catalog
from free_whisper.duration import billed_seconds
from free_whisper.models import (
    Model,
    Segment,
    TranscriptionRequest,
    TranscriptionResult,
    Word,
)
from free_whisper.providers.base import (
    ProviderCannotServe,
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderTransient,
    ProviderUnavailable,
)

_API_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def config_hint(self) -> str:
        return "Set GROQ_API_KEY (free plan, no card: console.groq.com)."

    def models(self) -> list[Model]:
        return [m for m in catalog() if m.provider == self.name]

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        if len(request.audio) > GROQ_MAX_FILE_BYTES:
            raise ProviderCannotServe(
                self.name,
                "file exceeds Groq free-plan 25 MB cap",
            )
        data: dict[str, str] = {
            "model": request.model.provider_model,
            "response_format": "verbose_json",
        }
        if request.language:
            data["language"] = request.language
        if request.prompt:
            data["prompt"] = request.prompt
        if request.word_timestamps:
            data["timestamp_granularities[]"] = "word"
        files = {"file": (request.filename, request.audio)}
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                response = await client.post(
                    _API_URL,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    data=data,
                    files=files,
                )
        except httpx.HTTPError as exc:
            raise ProviderTransient(self.name, f"network error: {exc}") from exc
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code == 429:
            raise ProviderQuotaExhausted(self.name, "Groq rate limit (429)")
        if response.status_code in (400, 413, 422):
            raise ProviderRejected(
                self.name, f"Groq rejected request: HTTP {response.status_code}"
            )
        if response.status_code != 200:
            raise ProviderTransient(
                self.name, f"Groq error: HTTP {response.status_code}"
            )
        payload = cast("dict[str, Any]", response.json())
        return self._parse(request, payload, latency_ms)

    def _parse(
        self,
        request: TranscriptionRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> TranscriptionResult:
        text = str(payload.get("text", "")).strip()
        duration = float(payload.get("duration", request.estimated_seconds) or 0.0)
        segments: list[Segment] = []
        for raw in cast("list[Any]", payload.get("segments") or []):
            seg = cast("dict[str, Any]", raw)
            segments.append(
                Segment(
                    start=float(seg.get("start", 0.0)),
                    end=float(seg.get("end", 0.0)),
                    text=str(seg.get("text", "")).strip(),
                )
            )
        words: list[Word] = []
        for raw in cast("list[Any]", payload.get("words") or []):
            word = cast("dict[str, Any]", raw)
            words.append(
                Word(
                    start=float(word.get("start", 0.0)),
                    end=float(word.get("end", 0.0)),
                    word=str(word.get("word", "")).strip(),
                )
            )
        if not segments and text:
            segments = [Segment(start=0.0, end=duration, text=text)]
        language = payload.get("language")
        return TranscriptionResult(
            text=text,
            segments=tuple(segments),
            words=tuple(words),
            language=str(language) if language else request.language,
            duration_seconds=duration,
            provider=self.name,
            model_id=request.model.id,
            commercial_rights=request.model.commercial_rights,
            seconds_billed=billed_seconds(self.name, duration),
            latency_ms=latency_ms,
        )

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, self.config_hint())
        return (True, "configured (free plan: 28,800 audio s/day)")
