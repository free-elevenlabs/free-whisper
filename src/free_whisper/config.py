"""Configuration from environment variables.

Security invariant: the server binds 127.0.0.1 by default. Binding any
non-loopback interface requires an API key; the server refuses to start
without one. API keys are read from the environment only and are never
logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def default_data_dir() -> Path:
    xdg = _env("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "free-whisper"


def default_model_dir() -> Path:
    xdg = _env("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "free-whisper" / "models"


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8791
    api_key: str = ""
    groq_api_key: str = ""
    deepgram_api_key: str = ""
    assemblyai_api_key: str = ""
    local_model: str = "base"
    quota_file: Path = Path("quota.json")
    model_dir: Path = Path("models")
    max_upload_bytes: int = 100 * 1024 * 1024
    provider_order: tuple[str, ...] = ("groq", "deepgram", "assemblyai", "local")

    @property
    def is_loopback_bind(self) -> bool:
        return self.host in {"127.0.0.1", "localhost", "::1"}

    def validate_bind(self) -> str | None:
        """Return an error message if the bind configuration is unsafe."""
        if not self.is_loopback_bind and not self.api_key:
            return (
                f"Refusing to bind {self.host} without an API key. "
                "Set FREE_WHISPER_API_KEY, or bind 127.0.0.1."
            )
        return None

    @classmethod
    def from_env(cls) -> Settings:
        order_raw = _env("FREE_WHISPER_PROVIDER_ORDER")
        order = (
            tuple(p.strip() for p in order_raw.split(",") if p.strip())
            if order_raw
            else ("groq", "deepgram", "assemblyai", "local")
        )
        quota_path = _env("FREE_WHISPER_QUOTA_FILE")
        model_path = _env("FREE_WHISPER_MODEL_DIR")
        return cls(
            host=_env("FREE_WHISPER_HOST", "127.0.0.1"),
            port=_env_int("FREE_WHISPER_PORT", 8791),
            api_key=_env("FREE_WHISPER_API_KEY"),
            groq_api_key=_env("GROQ_API_KEY"),
            deepgram_api_key=_env("DEEPGRAM_API_KEY"),
            assemblyai_api_key=_env("ASSEMBLYAI_API_KEY"),
            local_model=_env("FREE_WHISPER_LOCAL_MODEL", "base"),
            quota_file=Path(quota_path) if quota_path else default_data_dir() / "quota.json",
            model_dir=Path(model_path) if model_path else default_model_dir(),
            max_upload_bytes=_env_int(
                "FREE_WHISPER_MAX_UPLOAD_BYTES", 100 * 1024 * 1024
            ),
            provider_order=order,
        )


def mask_secret(secret: str) -> str:
    """Render a secret safe for logs: never more than a 2-char prefix."""
    if not secret:
        return "(unset)"
    return secret[:2] + "…(set)"
