"""Local faster-whisper provider (no key, unlimited, private).

Runs OpenAI's Whisper weights locally via faster-whisper (CTranslate2).
Requires the `local` extra: `uv tool install "free-whisper[local]"`.
Models download on first use into the model cache directory. Audio
never leaves the machine, and there is no quota: this is the tier the
router falls back to when every cloud allowance is spent.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import io
import time
from pathlib import Path
from typing import Any

from free_whisper.catalog import catalog
from free_whisper.models import (
    Model,
    Segment,
    TranscriptionRequest,
    TranscriptionResult,
    Word,
)
from free_whisper.providers.base import ProviderRejected, ProviderUnavailable

_LOCAL_MODELS = {"tiny", "base", "small", "medium", "large-v3"}


class LocalWhisperProvider:
    name = "local"

    def __init__(self, model_dir: Path, default_model: str = "base") -> None:
        self._model_dir = model_dir
        self._default_model = default_model
        self._loaded: dict[str, Any] = {}

    def _whisper_model_class(self) -> Any:
        try:
            module = importlib.import_module("faster_whisper")
        except ImportError as exc:
            raise ProviderUnavailable(self.name, self.config_hint()) from exc
        return module.WhisperModel

    def is_configured(self) -> bool:
        return importlib.util.find_spec("faster_whisper") is not None

    def config_hint(self) -> str:
        return 'Install the local extra: uv tool install "free-whisper[local]".'

    def models(self) -> list[Model]:
        return [m for m in catalog() if m.provider == self.name]

    def _load(self, model_name: str) -> Any:
        if model_name not in _LOCAL_MODELS:
            raise ProviderRejected(self.name, f"unknown local model: {model_name}")
        if model_name not in self._loaded:
            whisper_model = self._whisper_model_class()
            self._model_dir.mkdir(parents=True, exist_ok=True)
            self._loaded[model_name] = whisper_model(
                model_name,
                device="cpu",
                compute_type="int8",
                download_root=str(self._model_dir),
            )
        return self._loaded[model_name]

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        if not self.is_configured():
            raise ProviderUnavailable(self.name, self.config_hint())
        started = time.perf_counter()
        result = await asyncio.to_thread(self._transcribe_sync, request)
        latency_ms = (time.perf_counter() - started) * 1000
        return TranscriptionResult(
            text=result[0],
            segments=result[1],
            words=result[2],
            language=result[3],
            duration_seconds=result[4],
            provider=self.name,
            model_id=request.model.id,
            commercial_rights=request.model.commercial_rights,
            seconds_billed=0.0,
            latency_ms=latency_ms,
        )

    def _transcribe_sync(
        self, request: TranscriptionRequest
    ) -> tuple[str, tuple[Segment, ...], tuple[Word, ...], str | None, float]:
        model = self._load(request.model.provider_model)
        try:
            raw_segments, info = model.transcribe(
                io.BytesIO(request.audio),
                language=request.language,
                initial_prompt=request.prompt,
                word_timestamps=request.word_timestamps,
                vad_filter=True,
            )
            segments_iter: Any = raw_segments
            segments: list[Segment] = []
            words: list[Word] = []
            texts: list[str] = []
            for raw_seg in segments_iter:
                seg: Any = raw_seg
                text = str(seg.text).strip()
                texts.append(text)
                segments.append(
                    Segment(start=float(seg.start), end=float(seg.end), text=text)
                )
                seg_words: Any = seg.words or []
                for raw_word in seg_words:
                    word: Any = raw_word
                    words.append(
                        Word(
                            start=float(word.start),
                            end=float(word.end),
                            word=str(word.word).strip(),
                        )
                    )
        except ProviderRejected:
            raise
        except Exception as exc:  # faster-whisper raises RuntimeError on bad audio
            raise ProviderRejected(
                self.name, f"local transcription failed: {exc}"
            ) from exc
        duration = float(getattr(info, "duration", request.estimated_seconds))
        language = getattr(info, "language", None)
        return (
            " ".join(t for t in texts if t).strip(),
            tuple(segments),
            tuple(words),
            str(language) if language else request.language,
            duration,
        )

    async def health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return (False, self.config_hint())
        return (True, f"configured (faster-whisper, default model {self._default_model})")
