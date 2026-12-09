"""Regression 002: signup-credit buckets hard-stop at the stated credit.

Bug class: valuing Deepgram's $200 credit by raw rate division
($200 / $0.0043/min = 46,511 minutes) overstates the credit Deepgram
itself states (~43,000 minutes). A ledger using the larger figure
would admit ~3,500 minutes of transcription past the credit, which
Deepgram then bills pay-as-you-go — exactly the surprise bill the
ledger exists to prevent.

Failing behavior (pre-fix): the nova-3 bucket limit exceeds
43,000 * 60 seconds.
Fix: the bucket uses Deepgram's stated 43,000 minutes.

Teeth: restoring rate-division valuation makes the limit assertion
fail (2,790,697 s > 2,580,000 s).
"""

from __future__ import annotations

from free_whisper.catalog import (
    ASSEMBLYAI_POOL_SECONDS,
    catalog,
    quota_bucket,
    quota_buckets,
    seconds_multiplier,
)
from free_whisper.models import QuotaPeriod


def test_deepgram_nova3_bucket_uses_stated_minutes() -> None:
    model = next(m for m in catalog() if m.id == "deepgram:nova-3")
    bucket, period, limit = quota_bucket(model)
    assert bucket == "deepgram:nova-3"
    assert period is QuotaPeriod.LIFETIME
    assert limit == 43_000.0 * 60


def test_credit_buckets_are_lifetime_not_daily() -> None:
    for model in catalog():
        if model.provider in ("deepgram", "assemblyai"):
            _bucket, period, limit = quota_bucket(model)
            assert period is QuotaPeriod.LIFETIME, model.id
            assert limit is not None and limit > 0, model.id


def test_groq_bucket_is_daily_recurring() -> None:
    for model in catalog():
        if model.provider == "groq":
            _bucket, period, limit = quota_bucket(model)
            assert period is QuotaPeriod.DAILY, model.id
            assert limit == 28_800.0, model.id


def test_assemblyai_pool_is_prerecorded_185h_not_streaming_333h() -> None:
    # AssemblyAI's $50 pool is 185 h pre-recorded OR 333 h streaming.
    # free-whisper transcribes files: the pool bucket must be the
    # 185 h figure, shared by both models with rate-scaled spend.
    models = {m.id: m for m in catalog()}
    for model_id in ("assemblyai:universal-2", "assemblyai:assemblyai-stt-3-7"):
        bucket, period, limit = quota_bucket(models[model_id])
        assert bucket == "assemblyai:pool", model_id
        assert period is QuotaPeriod.LIFETIME, model_id
        assert limit == ASSEMBLYAI_POOL_SECONDS == 666_000.0, model_id
    universal = models["assemblyai:universal-2"]
    stt37 = models["assemblyai:assemblyai-stt-3-7"]
    assert seconds_multiplier(universal) < seconds_multiplier(stt37) < 1.0
    # $50 of Universal-2 audio (333.33 h at $0.15/h) exactly spends the pool.
    assert abs((50.0 / 0.15) * 3600 * seconds_multiplier(universal) - 666_000.0) < 1.0


def test_groq_buckets_are_per_model_hourly_and_daily() -> None:
    # Groq limits are per model and per organization: each model gets
    # its own 7,200 s/hour and 28,800 s/day buckets so alternation
    # truthfully doubles the recurring allowance to 16 h/day.
    for model in catalog():
        if model.provider != "groq":
            continue
        buckets = quota_buckets(model)
        assert (
            f"groq:{model.provider_model}",
            QuotaPeriod.HOURLY,
            7_200.0,
        ) in buckets, model.id
        assert (
            f"groq:{model.provider_model}",
            QuotaPeriod.DAILY,
            28_800.0,
        ) in buckets, model.id
