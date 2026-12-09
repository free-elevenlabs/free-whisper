"""Quota-aware router with quality-ordered failover.

Routing contract:
- An explicit model id (`groq:whisper-large-v3`, `local:small`, ...)
  is honored strictly: if that model's provider is unconfigured or its
  free allowance is spent, the request fails with the reason instead of
  silently substituting a different model.
- Auto model names (`whisper-1`, `auto`, ...) route across providers in
  the configured provider order, best quality tier first, failing over
  on quota exhaustion or transient errors, and ultimately to unlimited
  local Whisper.
- Every cloud call reserves estimated seconds in the quota ledger
  first (hard stop at the free allowance) and settles to the actual
  billed seconds afterwards. The ledger is the bill protection: the
  router would rather fail over than spend money.
"""

from __future__ import annotations

from dataclasses import replace

from free_whisper.catalog import AUTO_MODELS, catalog, quota_bucket, quota_buckets, seconds_multiplier
from free_whisper.duration import billed_seconds, estimate_seconds
from free_whisper.models import (
    Model,
    ProviderHealth,
    QuotaPeriod,
    TranscriptionRequest,
    TranscriptionResult,
)
from free_whisper.providers.base import (
    Provider,
    ProviderError,
    ProviderQuotaExhausted,
    ProviderRejected,
    ProviderUnavailable,
)
from free_whisper.quota import QuotaLedger


class RouterError(Exception):
    """No provider could serve the request; carries per-provider reasons."""

    def __init__(self, message: str, reasons: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.reasons = reasons


class UnknownModelError(RouterError):
    pass


class Router:
    def __init__(
        self,
        providers: list[Provider],
        ledger: QuotaLedger,
        provider_order: tuple[str, ...],
    ) -> None:
        self._providers = {p.name: p for p in providers}
        self._ledger = ledger
        self._order = provider_order
        self._catalog = catalog()
        self._by_id = {m.id: m for m in self._catalog}

    def models(self) -> list[Model]:
        return list(self._catalog)

    def resolve_model(self, model_name: str) -> Model | None:
        """Return the explicit Model, or None for auto-routing names."""
        if model_name in AUTO_MODELS:
            return None
        model = self._by_id.get(model_name)
        if model is not None:
            return model
        # Bare provider model names (whisper-large-v3-turbo, nova-3, ...)
        for candidate in self._catalog:
            if candidate.provider_model == model_name:
                return candidate
        raise UnknownModelError(
            f"unknown model: {model_name}",
            reasons=(f"known models: {', '.join(sorted(self._by_id))}",),
        )

    def _auto_candidates(self) -> list[Model]:
        order_index = {name: i for i, name in enumerate(self._order)}
        catalog_index = {m.id: i for i, m in enumerate(self._catalog)}
        candidates = [
            m
            for m in self._catalog
            if m.provider in self._providers
            and self._providers[m.provider].is_configured()
        ]
        candidates.sort(
            key=lambda m: (
                order_index.get(m.provider, 99),
                m.quality_tier,
                catalog_index[m.id],
            )
        )
        return candidates

    async def transcribe(
        self,
        audio: bytes,
        filename: str,
        model_name: str = "whisper-1",
        language: str | None = None,
        prompt: str | None = None,
        word_timestamps: bool = False,
    ) -> TranscriptionResult:
        explicit = self.resolve_model(model_name)
        estimated = estimate_seconds(audio, filename)
        if explicit is not None:
            return await self._transcribe_with(
                explicit, audio, filename, language, prompt, word_timestamps, estimated
            )
        reasons: list[str] = []
        fell_back: list[str] = []
        for model in self._auto_candidates():
            try:
                result = await self._transcribe_with(
                    model,
                    audio,
                    filename,
                    language,
                    prompt,
                    word_timestamps,
                    estimated,
                )
                if fell_back:
                    result = replace(result, fell_back_from=tuple(fell_back))
                return result
            except ProviderRejected:
                raise
            except ProviderError as exc:
                reasons.append(str(exc))
                fell_back.append(model.id)
        raise RouterError(
            "no provider could transcribe this audio",
            reasons=tuple(reasons)
            or ("no providers configured; set a provider API key or install the local extra",),
        )

    async def _transcribe_with(
        self,
        model: Model,
        audio: bytes,
        filename: str,
        language: str | None,
        prompt: str | None,
        word_timestamps: bool,
        estimated: float,
    ) -> TranscriptionResult:
        provider = self._providers.get(model.provider)
        if provider is None or not provider.is_configured():
            hint = provider.config_hint() if provider else "provider not installed"
            raise ProviderUnavailable(model.provider, hint)
        bucket, period, limit = quota_bucket(model)
        buckets = quota_buckets(model)
        reserve = billed_seconds(model.provider, estimated) * seconds_multiplier(model)
        reservations = [
            (b, p, lim, reserve) for (b, p, lim) in buckets
        ]
        if not self._ledger.try_reserve_all(reservations):
            raise ProviderQuotaExhausted(
                model.provider,
                f"free allowance spent for {bucket} "
                f"({self._ledger.used(bucket, period):.0f}/{limit:.0f} s)",
            )
        request = TranscriptionRequest(
            audio=audio,
            filename=filename,
            model=model,
            language=language,
            prompt=prompt,
            word_timestamps=word_timestamps,
            estimated_seconds=estimated,
        )
        try:
            result = await provider.transcribe(request)
        except ProviderError:
            self._ledger.refund_all(reservations, reserve)
            raise
        self._ledger.settle_all(reservations, result.seconds_billed, reserve)
        return result

    async def health(self) -> list[ProviderHealth]:
        report: list[ProviderHealth] = []
        for name in self._order:
            provider = self._providers.get(name)
            if provider is None:
                continue
            available, detail = await provider.health()
            models = [m for m in self._catalog if m.provider == name]
            if models:
                period, used, limit = self.provider_quota(name)
            else:
                period, limit, used = QuotaPeriod.UNLIMITED, None, 0.0
            report.append(
                ProviderHealth(
                    provider=name,
                    available=available,
                    configured=provider.is_configured(),
                    detail=detail,
                    quota_used=used,
                    quota_limit=limit,
                    quota_period=period,
                )
            )
        return report

    def quota_snapshot(self) -> dict[str, dict[str, float]]:
        return self._ledger.snapshot()

    def provider_quota(
        self, provider_name: str
    ) -> tuple[QuotaPeriod, float, float | None]:
        """(period, used seconds, limit seconds) aggregated per provider.

        Aggregates the provider's non-hourly buckets (Groq's two daily
        model buckets sum to the combined 57,600 s/day allowance).
        """
        models = [m for m in self._catalog if m.provider == provider_name]
        if not models:
            return (QuotaPeriod.UNLIMITED, 0.0, None)
        seen: dict[tuple[str, QuotaPeriod], float | None] = {}
        for model in models:
            for bucket, period, limit in quota_buckets(model):
                if period is QuotaPeriod.HOURLY:
                    continue
                seen[(bucket, period)] = limit
        period = next((p for _b, p in seen), QuotaPeriod.UNLIMITED)
        used = sum(self._ledger.used(b, p) for (b, p) in seen)
        limits = [limit for limit in seen.values() if limit is not None]
        limit = sum(limits) if limits else None
        return (period, used, limit)
