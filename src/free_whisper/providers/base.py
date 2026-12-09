"""Provider abstraction.

A provider turns a TranscriptionRequest into a TranscriptionResult.
Providers must raise ProviderError subclasses (never bare exceptions) for
expected failures so the router can fail over deterministically.
Providers must never log API keys.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from free_whisper.models import Model, TranscriptionRequest, TranscriptionResult


class ProviderError(Exception):
    """Base class for expected provider failures."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message


class ProviderUnavailable(ProviderError):
    """Provider is not configured or its dependency is missing."""


class ProviderQuotaExhausted(ProviderError):
    """Provider reported quota exhaustion (or the local ledger says so)."""


class ProviderRejected(ProviderError):
    """Provider rejected the request itself (bad audio, bad model, ...)."""


class ProviderCannotServe(ProviderError):
    """This provider cannot serve this request's shape (e.g. file too
    large for its free tier). Auto-routing fails over; an explicit
    model request surfaces the error."""


class ProviderTransient(ProviderError):
    """Transient failure (network, 5xx, rate limit): safe to fail over."""


@runtime_checkable
class Provider(Protocol):
    """Contract every STT provider adapter implements."""

    name: str

    def is_configured(self) -> bool:
        """True when credentials/dependencies needed to run are present."""
        ...

    def config_hint(self) -> str:
        """One-line human hint on how to enable this provider."""
        ...

    def models(self) -> list[Model]:
        """Models this provider contributes to the unified catalog."""
        ...

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        """Transcribe request.audio; raise ProviderError on expected failure."""
        ...

    async def health(self) -> tuple[bool, str]:
        """(reachable, detail) probe; must not consume quota."""
        ...
