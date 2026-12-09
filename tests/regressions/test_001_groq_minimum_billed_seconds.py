"""Regression 001: Groq's 10-second minimum must count against quota.

Bug class: reserving only the estimated audio duration for a short clip
undercounts Groq usage, because Groq counts every request as at least
10 seconds. With enough short clips the ledger would admit requests
past the 28,800 s/day free-plan cap and Groq would start returning
429s the router did not predict — or worse, on a paid upgrade, bill.

Failing behavior (pre-fix): a 1-second clip reserves 1 second.
Fix: `billed_seconds("groq", s)` returns max(10, s), and the router
reserves the billed figure, settling to the provider's actual billed
seconds afterwards.

Teeth: reverting `billed_seconds` to identity makes the first
assertion fail (reserve would be 1.0, not 10.0).
"""

from __future__ import annotations

from free_whisper.duration import billed_seconds
from free_whisper.models import QuotaPeriod
from free_whisper.quota import QuotaLedger
from tests.conftest import FakeProvider, make_wav


def test_groq_reservation_uses_ten_second_minimum() -> None:
    assert billed_seconds("groq", 1.0) == 10.0
    assert billed_seconds("groq", 9.99) == 10.0
    assert billed_seconds("groq", 10.0) == 10.0
    assert billed_seconds("groq", 10.01) == 10.01


async def test_short_clips_exhaust_daily_cap_at_billed_rate(
    make_router, ledger: QuotaLedger
) -> None:
    # 2,880 ten-second minimums exactly fill one model's 28,800 s/day cap.
    # Fill large-v3 completely and turbo to 28,790 s.
    assert ledger.try_reserve(
        "groq:whisper-large-v3", QuotaPeriod.DAILY, 28_800.0, 28_800.0
    )
    assert ledger.try_reserve(
        "groq:whisper-large-v3-turbo", QuotaPeriod.DAILY, 28_800.0, 28_790.0
    )
    router = make_router([FakeProvider("groq", duration=1.0), FakeProvider("local")])
    # One more 1 s clip bills 10 s: fits exactly (28,790 + 10 = 28,800).
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "groq"
    # The next 1 s clip would bill 10 s past the cap: must fail over.
    result = await router.transcribe(make_wav(1.0), "a.wav")
    assert result.provider == "local"
