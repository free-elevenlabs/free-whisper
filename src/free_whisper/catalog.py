"""Unified model catalog and verified free-allowance figures.

Every number here was verified against the provider's own pricing or
rate-limit pages on 2026-12-09 (see docs/providers.md for sources):

- Groq free plan (no card): whisper-large-v3 AND whisper-large-v3-turbo
  EACH get 20 requests/minute, 2,000 requests/day, 7,200 audio
  seconds/hour, 28,800 audio seconds/day, 25 MB per file, 10-second
  minimum per request. Limits are per model AND per organization —
  extra API keys in the same organization do not multiply quota.
  Alternating the two models yields up to 57,600 audio seconds/day
  (16 hours/day, ~480 hours/month recurring). The organization's
  console Limits page is authoritative for exact per-org numbers.
- Deepgram Pay As You Go: $200 free credit at signup, no card;
  Deepgram's pricing page states no expiration (re-verify at signup).
  Covers roughly 43,000 minutes (about 716 hours) of Nova-3
  transcription per Deepgram's own figure. One-time signup credit,
  not a monthly allowance.
- AssemblyAI: $50 starter credit pool, no card: up to 185 hours of
  pre-recorded transcription OR up to 333 hours of streaming.
  free-whisper transcribes files, so the honest figure is 185 hours.
  One-time starter credit, not a monthly allowance.
- Local faster-whisper: unlimited, no key, audio never leaves the
  machine.
"""

from __future__ import annotations

from free_whisper.models import CommercialRights, Model, QuotaPeriod

GROQ_DAILY_SECONDS = 28_800.0  # per model
GROQ_HOURLY_SECONDS = 7_200.0  # per model
GROQ_MAX_FILE_BYTES = 25 * 1024 * 1024
GROQ_MODELS = ("whisper-large-v3-turbo", "whisper-large-v3")

DEEPGRAM_CREDIT_USD = 200.0
DEEPGRAM_NOVA3_PRERECORDED_USD_PER_MIN = 0.0043
DEEPGRAM_NOVA3_MULTILINGUAL_USD_PER_MIN = 0.0052
# Deepgram states the $200 credit covers "roughly 43,000 minutes" of
# Nova-3 transcription. The ledger uses that stated figure for the
# monolingual bucket rather than the raw rate division ($200 / $0.0043
# = 46,511 min), so the hard stop never overstates the credit.
DEEPGRAM_NOVA3_STATED_MINUTES = 43_000.0

ASSEMBLYAI_CREDIT_USD = 50.0
ASSEMBLYAI_UNIVERSAL2_USD_PER_HOUR = 0.15
ASSEMBLYAI_STT37_USD_PER_HOUR = 0.21
# AssemblyAI states the $50 pool covers up to 185 h pre-recorded OR
# 333 h streaming. free-whisper transcribes files, so the ledger pool
# is the 185 h pre-recorded figure; per-model billed seconds are
# scaled by model rate over the pool's implied rate ($50 / 185 h) so
# total spend across models never exceeds the $50 pool.
ASSEMBLYAI_POOL_PRERECORDED_HOURS = 185.0
ASSEMBLYAI_POOL_SECONDS = ASSEMBLYAI_POOL_PRERECORDED_HOURS * 3600
ASSEMBLYAI_POOL_USD_PER_HOUR = ASSEMBLYAI_CREDIT_USD / ASSEMBLYAI_POOL_PRERECORDED_HOURS


def groq_monthly_seconds() -> float:
    """Recurring Groq allowance over a 30-day month, both models."""
    return GROQ_DAILY_SECONDS * len(GROQ_MODELS) * 30


def deepgram_credit_seconds(usd_per_min: float) -> float:
    return DEEPGRAM_CREDIT_USD / usd_per_min * 60


def seconds_multiplier(model: Model) -> float:
    """Scale factor from audio seconds to ledger seconds for a model.

    AssemblyAI models share one $50 pool denominated at the pool's
    implied rate; cheaper models consume the pool more slowly.
    """
    if model.id == "assemblyai:universal-2":
        return ASSEMBLYAI_UNIVERSAL2_USD_PER_HOUR / ASSEMBLYAI_POOL_USD_PER_HOUR
    if model.id == "assemblyai:assemblyai-stt-3-7":
        return ASSEMBLYAI_STT37_USD_PER_HOUR / ASSEMBLYAI_POOL_USD_PER_HOUR
    return 1.0


def headline_recurring_hours() -> float:
    return groq_monthly_seconds() / 3600


def headline_onetime_hours() -> float:
    """One-time signup-credit hours (never summed with recurring hours)."""
    return (
        DEEPGRAM_NOVA3_STATED_MINUTES * 60 + ASSEMBLYAI_POOL_SECONDS
    ) / 3600


def catalog() -> list[Model]:
    return [
        Model(
            id="groq:whisper-large-v3-turbo",
            provider="groq",
            provider_model="whisper-large-v3-turbo",
            name="Whisper Large v3 Turbo (Groq)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Fastest hosted Whisper; Groq free plan, 8 h/day on this model.",
        ),
        Model(
            id="groq:whisper-large-v3",
            provider="groq",
            provider_model="whisper-large-v3",
            name="Whisper Large v3 (Groq)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Accuracy-first hosted Whisper; Groq free plan, 8 h/day on this model.",
        ),
        Model(
            id="deepgram:nova-3",
            provider="deepgram",
            provider_model="nova-3",
            name="Nova-3 (Deepgram)",
            languages="60+ languages (monolingual models)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Deepgram Nova-3 pre-recorded; spends the $200 signup credit.",
        ),
        Model(
            id="deepgram:nova-3-multi",
            provider="deepgram",
            provider_model="nova-3",
            name="Nova-3 Multilingual (Deepgram)",
            languages="multilingual code-switching",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Nova-3 with multilingual detection; spends the $200 credit.",
        ),
        Model(
            id="assemblyai:universal-2",
            provider="assemblyai",
            provider_model="universal-2",
            name="Universal-2 (AssemblyAI)",
            languages="99 languages",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=2,
            word_timestamps=True,
            description="Broad-language AssemblyAI model; spends the $50 starter credit pool (185 h pre-recorded).",
        ),
        Model(
            id="assemblyai:assemblyai-stt-3-7",
            provider="assemblyai",
            provider_model="assemblyai-stt-3-7",
            name="STT-3.7 (AssemblyAI)",
            languages="32 languages with code-switching",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Accuracy-first AssemblyAI model; spends the $50 starter credit pool (185 h pre-recorded).",
        ),
        Model(
            id="local:large-v3",
            provider="local",
            provider_model="large-v3",
            name="Whisper Large v3 (local)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=1,
            word_timestamps=True,
            description="Local faster-whisper; unlimited, no key, private.",
        ),
        Model(
            id="local:small",
            provider="local",
            provider_model="small",
            name="Whisper Small (local)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=3,
            word_timestamps=True,
            description="Local faster-whisper; unlimited, no key, private.",
        ),
        Model(
            id="local:base",
            provider="local",
            provider_model="base",
            name="Whisper Base (local)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=4,
            word_timestamps=True,
            description="Local faster-whisper default; unlimited, no key, private.",
        ),
        Model(
            id="local:tiny",
            provider="local",
            provider_model="tiny",
            name="Whisper Tiny (local)",
            languages="multilingual (Whisper language set)",
            commercial_rights=CommercialRights.ALLOWED,
            quality_tier=5,
            word_timestamps=True,
            description="Fastest local Whisper; unlimited, no key, private.",
        ),
    ]


def quota_buckets(model: Model) -> list[tuple[str, QuotaPeriod, float | None]]:
    """Ledger buckets a request against this model must reserve.

    Groq limits are per model and per organization, so each Groq model
    gets its own hourly (7,200 s) and daily (28,800 s) buckets —
    alternating models truthfully doubles the recurring allowance.
    AssemblyAI models share one $50 pool bucket (185 h pre-recorded
    equivalent); per-model spend is scaled by `seconds_multiplier`.
    Deepgram models value the same $200 credit at their own rates.
    """
    if model.provider == "groq":
        bucket = f"groq:{model.provider_model}"
        return [
            (bucket, QuotaPeriod.HOURLY, GROQ_HOURLY_SECONDS),
            (bucket, QuotaPeriod.DAILY, GROQ_DAILY_SECONDS),
        ]
    if model.id == "deepgram:nova-3":
        return [
            (
                "deepgram:nova-3",
                QuotaPeriod.LIFETIME,
                DEEPGRAM_NOVA3_STATED_MINUTES * 60,
            )
        ]
    if model.id == "deepgram:nova-3-multi":
        return [
            (
                "deepgram:nova-3-multi",
                QuotaPeriod.LIFETIME,
                deepgram_credit_seconds(DEEPGRAM_NOVA3_MULTILINGUAL_USD_PER_MIN),
            )
        ]
    if model.provider == "assemblyai":
        return [("assemblyai:pool", QuotaPeriod.LIFETIME, ASSEMBLYAI_POOL_SECONDS)]
    return [(model.provider, QuotaPeriod.UNLIMITED, None)]


def quota_bucket(model: Model) -> tuple[str, QuotaPeriod, float | None]:
    """Primary (display) bucket for a model; see quota_buckets for all."""
    buckets = quota_buckets(model)
    for bucket in buckets:
        if bucket[1] is not QuotaPeriod.HOURLY:
            return bucket
    return buckets[0]


# OpenAI model names accepted as aliases for the router default.
AUTO_MODELS = {"whisper-1", "gpt-4o-transcribe", "gpt-4o-mini-transcribe", "auto"}
