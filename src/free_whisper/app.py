"""Application assembly: build the router from settings."""

from __future__ import annotations

from free_whisper.config import Settings
from free_whisper.providers.assemblyai import AssemblyAIProvider
from free_whisper.providers.base import Provider
from free_whisper.providers.deepgram import DeepgramProvider
from free_whisper.providers.groq import GroqProvider
from free_whisper.providers.local_whisper import LocalWhisperProvider
from free_whisper.quota import QuotaLedger
from free_whisper.router import Router


def build_router(settings: Settings) -> Router:
    providers: list[Provider] = [
        GroqProvider(settings.groq_api_key),
        DeepgramProvider(settings.deepgram_api_key),
        AssemblyAIProvider(settings.assemblyai_api_key),
        LocalWhisperProvider(settings.model_dir, settings.local_model),
    ]
    return Router(providers, QuotaLedger(settings.quota_file), settings.provider_order)
