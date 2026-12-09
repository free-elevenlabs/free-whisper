"""HTTP surface: OpenAI-compatible transcription endpoint."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from free_whisper.config import Settings
from free_whisper.quota import QuotaLedger
from free_whisper.router import Router
from free_whisper.server import create_app
from tests.conftest import FakeProvider, make_wav


def _client(tmp_path: Path, api_key: str = "") -> TestClient:
    settings = Settings(
        api_key=api_key,
        quota_file=tmp_path / "quota.json",
        max_upload_bytes=1024 * 1024,
    )
    router = Router(
        [FakeProvider("groq"), FakeProvider("local")],
        QuotaLedger(settings.quota_file),
        settings.provider_order,
    )
    return TestClient(create_app(settings, router))


def test_transcription_json(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "hello world"
    assert body["free_whisper"]["provider"] == "groq"
    assert body["free_whisper"]["commercial_rights"] == "allowed"


def test_transcription_srt(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1", "response_format": "srt"},
    )
    assert response.status_code == 200
    assert "00:00:00,000 --> 00:00:12,000" in response.text


def test_transcription_verbose_json_has_segments(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1", "response_format": "verbose_json"},
    )
    body = response.json()
    assert body["segments"][0]["text"] == "hello world"
    assert body["duration"] == 12.0


def test_oversized_upload_rejected(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", b"\x00" * (2 * 1024 * 1024), "audio/wav")},
        data={"model": "whisper-1"},
    )
    assert response.status_code == 413


def test_bad_response_format_rejected(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1", "response_format": "yaml"},
    )
    assert response.status_code == 400


def test_auth_required_when_key_set(tmp_path: Path) -> None:
    client = _client(tmp_path, api_key="secret")
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1"},
    )
    assert response.status_code == 401
    response = client.post(
        "/v1/audio/transcriptions",
        files={"file": ("a.wav", make_wav(1.0), "audio/wav")},
        data={"model": "whisper-1"},
        headers={"Authorization": "Bearer secret"},
    )
    assert response.status_code == 200


def test_models_and_health(tmp_path: Path) -> None:
    client = _client(tmp_path)
    models = client.get("/v1/models").json()
    ids = {entry["id"] for entry in models["data"]}
    assert "whisper-1" in ids
    assert "groq:whisper-large-v3-turbo" in ids
    health = client.get("/health").json()
    groq = next(p for p in health["providers"] if p["provider"] == "groq")
    # Two per-model daily buckets aggregate to 57,600 s/day (16 h/day).
    assert groq["quota_limit_seconds"] == 57_600.0
    assert groq["quota_period"] == "daily"


def test_non_loopback_bind_refused_without_key() -> None:
    settings = Settings(host="0.0.0.0", api_key="")
    assert settings.validate_bind() is not None
    settings = Settings(host="0.0.0.0", api_key="secret")
    assert settings.validate_bind() is None
