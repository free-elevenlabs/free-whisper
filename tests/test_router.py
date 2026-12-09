"""Router: failover, quota hard stops, explicit-model strictness."""

from __future__ import annotations

import pytest

from free_whisper.models import QuotaPeriod
from free_whisper.providers.base import ProviderQuotaExhausted, ProviderUnavailable
from free_whisper.quota import QuotaLedger
from free_whisper.router import RouterError, UnknownModelError
from tests.conftest import FakeProvider, make_wav


async def test_auto_routes_to_first_configured_provider(make_router) -> None:
    groq = FakeProvider("groq")
    local = FakeProvider("local")
    router = make_router([groq, local])
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "groq"
    assert result.fell_back_from == ()


async def test_failover_on_transient_error(make_router) -> None:
    groq = FakeProvider("groq", fail_times=10)
    deepgram = FakeProvider("deepgram")
    router = make_router([groq, deepgram])
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "deepgram"
    assert result.fell_back_from == ("groq:whisper-large-v3-turbo", "groq:whisper-large-v3")


async def test_quota_exhaustion_fails_over(make_router, ledger: QuotaLedger) -> None:
    # Spend both Groq models' daily allowances in the ledger first.
    for bucket in ("groq:whisper-large-v3-turbo", "groq:whisper-large-v3"):
        assert ledger.try_reserve(bucket, QuotaPeriod.DAILY, 28_800.0, 28_800.0)
    groq = FakeProvider("groq")
    local = FakeProvider("local")
    router = make_router([groq, local])
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "local"
    assert groq.calls == 0


async def test_groq_model_alternation_uses_both_daily_buckets(
    make_router, ledger: QuotaLedger
) -> None:
    # Turbo's daily bucket is spent; large-v3 must serve instead.
    assert ledger.try_reserve(
        "groq:whisper-large-v3-turbo", QuotaPeriod.DAILY, 28_800.0, 28_800.0
    )
    router = make_router([FakeProvider("groq"), FakeProvider("local")])
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.model_id == "groq:whisper-large-v3"
    assert result.fell_back_from == ("groq:whisper-large-v3-turbo",)


async def test_groq_hourly_bucket_blocks_within_the_hour(
    make_router, ledger: QuotaLedger
) -> None:
    for bucket in ("groq:whisper-large-v3-turbo", "groq:whisper-large-v3"):
        assert ledger.try_reserve(bucket, QuotaPeriod.HOURLY, 7_200.0, 7_200.0)
    router = make_router([FakeProvider("groq"), FakeProvider("local")])
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "local"


async def test_oversized_file_routes_past_groq(make_router) -> None:
    from free_whisper.catalog import GROQ_MAX_FILE_BYTES
    from free_whisper.providers.base import ProviderCannotServe

    class CappedGroq(FakeProvider):
        async def transcribe(self, request):  # type: ignore[override]
            if len(request.audio) > GROQ_MAX_FILE_BYTES:
                raise ProviderCannotServe(self.name, "file exceeds 25 MB cap")
            return await super().transcribe(request)

    router = make_router([CappedGroq("groq"), FakeProvider("local")])
    big = make_wav(1.0) + b"\x00" * GROQ_MAX_FILE_BYTES
    result = await router.transcribe(big, "big.wav")
    assert result.provider == "local"


async def test_explicit_model_is_strict(make_router, ledger: QuotaLedger) -> None:
    assert ledger.try_reserve(
        "groq:whisper-large-v3", QuotaPeriod.DAILY, 28_800.0, 28_800.0
    )
    router = make_router([FakeProvider("groq"), FakeProvider("local")])
    with pytest.raises(ProviderQuotaExhausted):
        await router.transcribe(
            make_wav(1.0), "a.wav", model_name="groq:whisper-large-v3"
        )


async def test_explicit_unconfigured_model_errors(make_router) -> None:
    router = make_router([FakeProvider("groq", configured=False)])
    with pytest.raises(ProviderUnavailable):
        await router.transcribe(
            make_wav(1.0), "a.wav", model_name="groq:whisper-large-v3-turbo"
        )


async def test_unknown_model_rejected(make_router) -> None:
    router = make_router([FakeProvider("local")])
    with pytest.raises(UnknownModelError):
        await router.transcribe(make_wav(1.0), "a.wav", model_name="nope-9000")


async def test_no_providers_configured(make_router) -> None:
    router = make_router([FakeProvider("groq", configured=False)])
    with pytest.raises(RouterError):
        await router.transcribe(make_wav(1.0), "a.wav")


async def test_settlement_uses_actual_billed_seconds(
    make_router, ledger: QuotaLedger
) -> None:
    groq = FakeProvider("groq", duration=30.0)
    router = make_router([groq])
    await router.transcribe(make_wav(1.0), "a.wav")
    # Reserved the 10 s Groq minimum for a 1 s estimate, settled to 30 s.
    assert ledger.used("groq:whisper-large-v3-turbo", QuotaPeriod.DAILY) == 30.0
    assert ledger.used("groq:whisper-large-v3-turbo", QuotaPeriod.HOURLY) == 30.0
