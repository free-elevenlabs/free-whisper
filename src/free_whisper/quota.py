"""Audio-seconds quota ledger with a hard stop.

Invariant: the ledger never lets a cloud provider be called past its
published free allowance. Groq's free plan is rate-limited rather than
billed, but Deepgram and AssemblyAI spend down a finite signup credit and
then bill pay-as-you-go — so the ledger is the user's bill protection:
when a provider's free seconds are spent, the router fails over to the
next provider (ultimately to unlimited local Whisper) instead of
spending money.

Allowances come in three shapes:
- HOURLY + DAILY: Groq free plan, 7,200 audio seconds/hour and 28,800
  audio seconds/day, each per model (limits are per model and per
  organization). Alternating the two models yields 16 hours/day.
- LIFETIME: one-time signup credits, tracked in seconds (Deepgram
  $200 ≈ 43,000 stated minutes; AssemblyAI $50 pool = 185 h
  pre-recorded equivalent, spent at per-model rate-scaled seconds).

Usage is stored per provider per period bucket in a small JSON file.
Writes are atomic (write-temp-then-rename) and guarded by a lock so
concurrent requests cannot double-spend the last seconds. Reservations
use an estimated duration; `settle` corrects the reservation to the
actual billed duration once the provider responds.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from free_whisper.models import QuotaPeriod


def current_day(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.strftime("%Y-%m-%d")


def current_hour(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H")


def period_bucket(period: QuotaPeriod, now: datetime | None = None) -> str:
    if period is QuotaPeriod.DAILY:
        return current_day(now)
    if period is QuotaPeriod.HOURLY:
        return current_hour(now)
    return "lifetime"


class QuotaLedger:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, float]] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw: Any = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._data = {}
            return
        cleaned: dict[str, dict[str, float]] = {}
        if isinstance(raw, dict):
            raw_map = cast("dict[Any, Any]", raw)
            for bucket_obj, per_provider_obj in raw_map.items():
                if not isinstance(bucket_obj, str) or not isinstance(
                    per_provider_obj, dict
                ):
                    continue
                per_provider = cast("dict[Any, Any]", per_provider_obj)
                bucket: dict[str, float] = {}
                for key_obj, value_obj in per_provider.items():
                    if isinstance(key_obj, str) and isinstance(
                        value_obj, (int, float)
                    ):
                        bucket[key_obj] = float(value_obj)
                cleaned[bucket_obj] = bucket
        self._data = cleaned

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._data, indent=2, sort_keys=True), encoding="utf-8"
        )
        tmp.replace(self._path)

    def used(self, provider: str, period: QuotaPeriod) -> float:
        with self._lock:
            return self._data.get(period_bucket(period), {}).get(provider, 0.0)

    def remaining(
        self, provider: str, period: QuotaPeriod, limit: float | None
    ) -> float | None:
        if limit is None:
            return None
        return max(0.0, limit - self.used(provider, period))

    def can_afford(
        self, provider: str, period: QuotaPeriod, limit: float | None, seconds: float
    ) -> bool:
        """True if spending `seconds` keeps the provider within its allowance."""
        if limit is None:
            return True
        return self.used(provider, period) + seconds <= limit

    def try_reserve(
        self, provider: str, period: QuotaPeriod, limit: float | None, seconds: float
    ) -> bool:
        """Atomically reserve `seconds` against the free allowance.

        Returns False (reserving nothing) if the reservation would cross
        the limit. Call `settle` with the actual billed seconds once the
        provider responds, or `refund` if the call fails.
        """
        if seconds < 0:
            raise ValueError("seconds must be >= 0")
        with self._lock:
            bucket = period_bucket(period)
            used = self._data.get(bucket, {}).get(provider, 0.0)
            if limit is not None and used + seconds > limit:
                return False
            self._data.setdefault(bucket, {})[provider] = used + seconds
            self._save_locked()
            return True

    def try_reserve_all(
        self, reservations: list[tuple[str, QuotaPeriod, float | None, float]]
    ) -> bool:
        """Atomically reserve against several buckets (e.g. hourly + daily).

        All-or-nothing: if any bucket would cross its limit, nothing is
        reserved. Each entry is (bucket, period, limit, seconds).
        """
        for _bucket, _period, _limit, seconds in reservations:
            if seconds < 0:
                raise ValueError("seconds must be >= 0")
        with self._lock:
            staged: list[tuple[str, str, float]] = []
            for bucket, period, limit, seconds in reservations:
                key = period_bucket(period)
                used = self._data.get(key, {}).get(bucket, 0.0)
                # Account for earlier staged entries on the same bucket.
                used += sum(s for k, b, s in staged if k == key and b == bucket)
                if limit is not None and used + seconds > limit:
                    return False
                staged.append((key, bucket, seconds))
            for key, bucket, seconds in staged:
                current = self._data.setdefault(key, {}).get(bucket, 0.0)
                self._data[key][bucket] = current + seconds
            self._save_locked()
            return True

    def settle_all(
        self,
        reservations: list[tuple[str, QuotaPeriod, float | None, float]],
        actual_seconds: float,
        reserved_seconds: float,
    ) -> None:
        """Settle every bucket of a multi-bucket reservation to actual seconds."""
        for bucket, period, _limit, _seconds in reservations:
            self.settle(bucket, period, reserved_seconds, actual_seconds)

    def refund_all(
        self,
        reservations: list[tuple[str, QuotaPeriod, float | None, float]],
        seconds: float,
    ) -> None:
        for bucket, period, _limit, _s in reservations:
            self.refund(bucket, period, seconds)

    def settle(
        self,
        provider: str,
        period: QuotaPeriod,
        reserved_seconds: float,
        actual_seconds: float,
    ) -> None:
        """Correct a reservation to the provider's actual billed seconds."""
        with self._lock:
            bucket = period_bucket(period)
            used = self._data.get(bucket, {}).get(provider, 0.0)
            corrected = max(0.0, used - reserved_seconds + actual_seconds)
            self._data.setdefault(bucket, {})[provider] = corrected
            self._save_locked()

    def refund(self, provider: str, period: QuotaPeriod, seconds: float) -> None:
        with self._lock:
            bucket = period_bucket(period)
            used = self._data.get(bucket, {}).get(provider, 0.0)
            self._data.setdefault(bucket, {})[provider] = max(0.0, used - seconds)
            self._save_locked()

    def snapshot(self) -> dict[str, dict[str, float]]:
        with self._lock:
            return {b: dict(p) for b, p in self._data.items()}
