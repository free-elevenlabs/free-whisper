"""Core data models for the free-whisper router.

Invariant: every transcription result carries the provider that produced
it and the commercial-rights label of that provider's output, so callers
can always tell what they may do with the transcript they received.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CommercialRights(str, Enum):
    """Commercial-use status of transcripts produced by a provider."""

    ALLOWED = "allowed"
    PAID_TIER_ONLY = "paid_tier_only"
    NON_COMMERCIAL = "non_commercial"
    UNOFFICIAL_UNCLEAR = "unofficial_unclear"


class ResponseFormat(str, Enum):
    JSON = "json"
    TEXT = "text"
    SRT = "srt"
    VTT = "vtt"
    VERBOSE_JSON = "verbose_json"


class QuotaPeriod(str, Enum):
    """How a provider's free allowance resets."""

    HOURLY = "hourly"  # Groq free plan: audio seconds per UTC hour, per model
    DAILY = "daily"  # Groq free plan: audio seconds per UTC day, per model
    LIFETIME = "lifetime"  # one-time signup credits (Deepgram, AssemblyAI)
    UNLIMITED = "unlimited"  # local providers


@dataclass(frozen=True)
class Model:
    """One transcription model in the unified catalog.

    `id` is the router-wide identifier in `provider:model` form.
    `provider_model` is the name the provider itself expects.
    """

    id: str
    provider: str
    provider_model: str
    name: str
    languages: str  # human summary, e.g. "99 languages" or "multilingual"
    commercial_rights: CommercialRights
    quality_tier: int  # lower is better; used for failover ordering
    word_timestamps: bool = False
    description: str = ""


@dataclass(frozen=True)
class Segment:
    """One timed transcript segment: [start, end) seconds plus its text."""

    start: float
    end: float
    text: str
    speaker: str | None = None


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    word: str


@dataclass(frozen=True)
class TranscriptionRequest:
    audio: bytes
    filename: str
    model: Model
    language: str | None = None
    prompt: str | None = None
    word_timestamps: bool = False
    estimated_seconds: float = 0.0


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    segments: tuple[Segment, ...]
    words: tuple[Word, ...]
    language: str | None
    duration_seconds: float
    provider: str
    model_id: str
    commercial_rights: CommercialRights
    seconds_billed: float
    latency_ms: float
    fell_back_from: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    available: bool
    configured: bool
    detail: str
    quota_used: float
    quota_limit: float | None  # None means unlimited (local providers)
    quota_period: QuotaPeriod

    @property
    def quota_remaining(self) -> float | None:
        if self.quota_limit is None:
            return None
        return max(0.0, self.quota_limit - self.quota_used)
