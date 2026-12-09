"""Deepgram pre-recorded transcription provider (BYOK, $200 signup credit).

Deepgram Pay As You Go starts with a $200 credit (no card, no expiry);
Nova-3 pre-recorded is $0.0043/min, so the credit covers roughly 43,000
minutes (verified 2026-12-09 against Deepgram's pricing page). The
ledger tracks the credit in seconds at each model's rate and hard-stops
before it is spent, because Deepgram bills pay-as-you-go afterwards.
"""

from __future__ import annotations

import time
from typing import Any, cast

import httpx

from free_whisper.catalog import catalog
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

_API_URL = "https://api.deepgram.com/v1/listen"

_CONTENT_TYPES = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "flac": "audio/flac",
    "webm": "audio/webm",
}


def _content_type(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return _CONTENT_TYPES.get(ext, "application/octet-stream")


class DeepgramProvider:
    name = "deepgram"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def config_hint(self) -> str:
        return "Set DEEPGRAM_API_KEY ($200 free credit, no card: deepgram.com)."

    def models(self) -> list[Model]:
        return [m for m in catalog() if m.provider == self.name]

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        params: dict[str, str] = {
            "model": request.model.provider_model,
            "smart_format": "true",
            "utterances": "true",
        }
        if request.model.id == "deepgram:nova-3-multi":
            params["language"] = "multi"
        elif request.language:
            params["language"] = request.language
        else:
            params["detect_language"] = "true"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=600.0) as client:
                response = await client.post(
                    _API_URL,
                    params=params,
                    headers={
                        "Authorization": f"Token {self._api_key}",
                        "Content-Type": _content_type(request.filename),
                    },
                    content=request.audio,
                )
        except httpx.HTTPError as exc:
            raise ProviderTransient(self.name, f"network error: {exc}") from exc
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code in (401, 403):
            raise ProviderUnavailable(
                self.name, "Deepgram rejected the API key (check DEEPGRAM_API_KEY)"
            )
        if response.status_code == 402:
            raise ProviderQuotaExhausted(self.name, "Deepgram credit exhausted (402)")
        if response.status_code in (400, 413, 422):
            raise ProviderRejected(
                self.name, f"Deepgram rejected request: HTTP {response.status_code}"
            )
        if response.status_code != 200:
            raise ProviderTransient(
                self.name, f"Deepgram error: HTTP {response.status_code}"
            )
        payload = cast("dict[str, Any]", response.json())
        return self._parse(request, payload, latency_ms)

    def _parse(
        self,
        request: TranscriptionRequest,
        payload: dict[str, Any],
        latency_ms: float,
    ) -> TranscriptionResult:
        results = cast("dict[str, Any]", payload.get("results") or {})
        metadata = cast("dict[str, Any]", payload.get("metadata") or {})
        duration = float(metadata.get("duration", request.estimated_seconds) or 0.0)
        channels = cast("list[Any]", results.get("channels") or [])
        text = ""
        words: list[Word] = []
        language: str | None = request.language
        if channels:
            channel = cast("dict[str, Any]", channels[0])
            detected = channel.get("detected_language")
            if detected:
                language = str(detected)
            alternatives = cast("list[Any]", channel.get("alternatives") or [])
            if alternatives:
                alt = cast("dict[str, Any]", alternatives[0])
                text = str(alt.get("transcript", "")).strip()
                for raw in cast("list[Any]", alt.get("words") or []):
                    word = cast("dict[str, Any]", raw)
                    words.append(
                        Word(
                            start=float(word.get("start", 0.0)),
                            end=float(word.get("end", 0.0)),
                            word=str(
                                word.get("punctuated_word") or word.get("word", "")
                            ).strip(),
                        )
                    )
        segments: list[Segment] = []
        for raw in cast("list[Any]", results.get("utterances") or []):
            utt = cast("dict[str, Any]", raw)
            segments.append(
                Segment(
                    start=float(utt.get("start", 0.0)),
                    end=float(utt.get("end", 0.0)),
                    text=str(utt.get("transcript", "")).strip(),
                )
            )
        if not segments and text:
            segments = [Segment(start=0.0, end=duration, text=text)]
        return TranscriptionResult(
            text=text,
            segments=tuple(segments),
            words=tuple(words),
            language=language,
            duration_seconds=duration,
            provider=self.name,
            model_id=request.model.id,
            commercial_rights=request.model.commercial_rights,
            seconds_billed=duration,
            latency_ms=latency_ms,
        )

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, self.config_hint())
        return (True, "configured ($200 signup credit, ledger-tracked)")
