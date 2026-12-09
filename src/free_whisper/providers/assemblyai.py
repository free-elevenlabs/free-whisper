"""AssemblyAI pre-recorded transcription provider (BYOK, $50 signup credit).

New AssemblyAI accounts get $50 in free credits (no card, no expiry);
Universal-2 is $0.15/hour and STT-3.7 is $0.21/hour (verified 2026-12-09
against AssemblyAI's pricing page). The ledger tracks the credit in
seconds at each model's rate and hard-stops before it is spent, because
AssemblyAI bills pay-as-you-go afterwards. Transcription is
submit-and-poll: upload, create transcript, poll until completed.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, cast

import httpx

from free_whisper.catalog import catalog, seconds_multiplier
from free_whisper.models import (
    Model,
    Segment,
    TranscriptionRequest,
    TranscriptionResult,
    Word,
)
from free_whisper.providers.base import (
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderTransient,
    ProviderUnavailable,
)

_BASE = "https://api.assemblyai.com/v2"
_POLL_INTERVAL_SECONDS = 3.0
_POLL_TIMEOUT_SECONDS = 1800.0


class AssemblyAIProvider:
    name = "assemblyai"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def config_hint(self) -> str:
        return "Set ASSEMBLYAI_API_KEY ($50 free credits, no card: assemblyai.com)."

    def models(self) -> list[Model]:
        return [m for m in catalog() if m.provider == self.name]

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        headers = {"authorization": self._api_key}
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                upload = await client.post(
                    f"{_BASE}/upload", headers=headers, content=request.audio
                )
                self._raise_for_status(upload, "upload")
                upload_url = str(
                    cast("dict[str, Any]", upload.json()).get("upload_url", "")
                )
                body: dict[str, Any] = {
                    "audio_url": upload_url,
                    "speech_models": [request.model.provider_model],
                    "punctuate": True,
                    "format_text": True,
                }
                if request.language:
                    body["language_code"] = request.language
                else:
                    body["language_detection"] = True
                created = await client.post(
                    f"{_BASE}/transcript", headers=headers, json=body
                )
                self._raise_for_status(created, "create transcript")
                transcript_id = str(
                    cast("dict[str, Any]", created.json()).get("id", "")
                )
                payload = await self._poll(client, headers, transcript_id)
        except httpx.HTTPError as exc:
            raise ProviderTransient(self.name, f"network error: {exc}") from exc
        latency_ms = (time.perf_counter() - started) * 1000
        return self._parse(request, payload, latency_ms)

    def _raise_for_status(self, response: httpx.Response, step: str) -> None:
        if response.status_code in (401, 403):
            raise ProviderUnavailable(
                self.name, "AssemblyAI rejected the API key (check ASSEMBLYAI_API_KEY)"
            )
        if response.status_code == 402:
            raise ProviderQuotaExhausted(
                self.name, "AssemblyAI credit exhausted (402)"
            )
        if response.status_code in (400, 413, 422):
            raise ProviderRejected(
                self.name,
                f"AssemblyAI rejected {step}: HTTP {response.status_code}",
            )
        if response.status_code not in (200, 201):
            raise ProviderTransient(
                self.name, f"AssemblyAI {step} error: HTTP {response.status_code}"
            )

    async def _poll(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        transcript_id: str,
    ) -> dict[str, Any]:
        deadline = time.perf_counter() + _POLL_TIMEOUT_SECONDS
        while time.perf_counter() < deadline:
            response = await client.get(
                f"{_BASE}/transcript/{transcript_id}", headers=headers
            )
            self._raise_for_status(response, "poll")
            payload = cast("dict[str, Any]", response.json())
            status = str(payload.get("status", ""))
            if status == "completed":
                return payload
            if status == "error":
                raise ProviderRejected(
                    self.name,
                    f"AssemblyAI transcription error: {payload.get('error', 'unknown')}",
                )
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)
        raise ProviderTransient(self.name, "AssemblyAI transcription timed out")

    def _parse(
        self,
        request: TranscriptionRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> TranscriptionResult:
        text = str(payload.get("text") or "").strip()
        duration = float(payload.get("audio_duration") or request.estimated_seconds)
        words: list[Word] = []
        for raw in cast("list[Any]", payload.get("words") or []):
            word = cast("dict[str, Any]", raw)
            words.append(
                Word(
                    start=float(word.get("start", 0)) / 1000.0,
                    end=float(word.get("end", 0)) / 1000.0,
                    word=str(word.get("text", "")).strip(),
                )
            )
        segments = _segments_from_words(words, text, duration)
        language = payload.get("language_code")
        return TranscriptionResult(
            text=text,
            segments=segments,
            words=tuple(words),
            language=str(language) if language else request.language,
            duration_seconds=duration,
            provider=self.name,
            model_id=request.model.id,
            commercial_rights=request.model.commercial_rights,
            seconds_billed=duration * seconds_multiplier(request.model),
            latency_ms=latency_ms,
        )

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, self.config_hint())
        return (True, "configured ($50 starter credit pool, ledger-tracked)")


def _segments_from_words(
    words: list[Word], text: str, duration: float
) -> tuple[Segment, ...]:
    """Group words into sentence-ish segments for subtitle rendering."""
    if not words:
        return (Segment(start=0.0, end=duration, text=text),) if text else ()
    segments: list[Segment] = []
    current: list[Word] = []
    for word in words:
        current.append(word)
        span = current[-1].end - current[0].start
        if word.word.endswith((".", "!", "?", "…")) or span > 8.0:
            segments.append(
                Segment(
                    start=current[0].start,
                    end=current[-1].end,
                    text=" ".join(w.word for w in current),
                )
            )
            current = []
    if current:
        segments.append(
            Segment(
                start=current[0].start,
                end=current[-1].end,
                text=" ".join(w.word for w in current),
            )
        )
    return tuple(segments)
