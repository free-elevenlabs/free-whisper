"""Quota ledger: hard stops, reservations, settlement, periods."""

from __future__ import annotations

from pathlib import Path

import pytest

from free_whisper.models import QuotaPeriod
from free_whisper.quota import QuotaLedger


def test_reserve_and_settle(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 40.0)
    assert ledger.used("groq", QuotaPeriod.DAILY) == 40.0
    ledger.settle("groq", QuotaPeriod.DAILY, 40.0, 25.0)
    assert ledger.used("groq", QuotaPeriod.DAILY) == 25.0


def test_hard_stop_at_limit(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 90.0)
    assert not ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 20.0)
    assert ledger.used("groq", QuotaPeriod.DAILY) == 90.0


def test_refund_releases_reservation(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 50.0)
    ledger.refund("groq", QuotaPeriod.DAILY, 50.0)
    assert ledger.used("groq", QuotaPeriod.DAILY) == 0.0
    assert ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 100.0)


def test_lifetime_bucket_is_separate_from_daily(ledger: QuotaLedger) -> None:
    assert ledger.try_reserve("deepgram:nova-3", QuotaPeriod.LIFETIME, 1000.0, 10.0)
    assert ledger.used("deepgram:nova-3", QuotaPeriod.LIFETIME) == 10.0
    assert ledger.used("deepgram:nova-3", QuotaPeriod.DAILY) == 0.0


def test_unlimited_never_blocks(ledger: QuotaLedger) -> None:
    assert ledger.can_afford("local", QuotaPeriod.UNLIMITED, None, 10**9)
    assert ledger.try_reserve("local", QuotaPeriod.UNLIMITED, None, 10**9)


def test_persistence_across_instances(tmp_path: Path) -> None:
    path = tmp_path / "quota.json"
    first = QuotaLedger(path)
    assert first.try_reserve("groq", QuotaPeriod.DAILY, 100.0, 30.0)
    second = QuotaLedger(path)
    assert second.used("groq", QuotaPeriod.DAILY) == 30.0


def test_negative_seconds_rejected(ledger: QuotaLedger) -> None:
    with pytest.raises(ValueError):
        ledger.try_reserve("groq", QuotaPeriod.DAILY, 100.0, -1.0)
