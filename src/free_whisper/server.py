"""OpenAI-compatible HTTP server.

Endpoints:
- POST /v1/audio/transcriptions  OpenAI-compatible transcription
  (multipart upload; drop-in for the OpenAI SDK: point base_url at this
  server and existing code works).
- GET  /v1/audio/models          unified model catalog with rights labels.
- GET  /v1/models                OpenAI-style model list.
- GET  /health                   provider health + quota snapshot (JSON).
- GET  /                         status page (quota bars, provider health).

Security: binds 127.0.0.1 by default; non-loopback binds require an API
key (enforced at startup). Uploads are size-capped; audio bytes are
never written to disk by the server.
"""

from __future__ import annotations

import html
from typing import Any

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from free_whisper import __version__
from free_whisper.catalog import headline_onetime_hours, headline_recurring_hours
from free_whisper.config import Settings
from free_whisper.models import ResponseFormat, TranscriptionResult
from free_whisper.providers.base import (
    ProviderCannotServe,
    ProviderError,
    ProviderRejected,
)
from free_whisper.router import Router, RouterError
from free_whisper.subtitles import format_srt, format_vtt


def _result_json(result: TranscriptionResult, verbose: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {"text": result.text}
    if verbose:
        payload["task"] = "transcribe"
        payload["language"] = result.language
        payload["duration"] = result.duration_seconds
        payload["segments"] = [
            {
                "id": index,
                "start": segment.start,
                "end": segment.end,
                "text": segment.text,
            }
            for index, segment in enumerate(result.segments)
        ]
        if result.words:
            payload["words"] = [
                {"start": word.start, "end": word.end, "word": word.word}
                for word in result.words
            ]
    payload["free_whisper"] = {
        "provider": result.provider,
        "model": result.model_id,
        "commercial_rights": result.commercial_rights.value,
        "seconds_billed": result.seconds_billed,
        "latency_ms": round(result.latency_ms, 1),
        "fell_back_from": list(result.fell_back_from),
    }
    return payload


def create_app(settings: Settings, router: Router) -> FastAPI:
    app = FastAPI(title="free-whisper", version=__version__)
    app.state.settings = settings
    app.state.router = router

    async def require_auth(authorization: str | None = Header(default=None)) -> None:
        if not settings.api_key:
            return
        if authorization != f"Bearer {settings.api_key}":
            raise HTTPException(status_code=401, detail="invalid or missing API key")

    @app.post("/v1/audio/transcriptions", dependencies=[Depends(require_auth)])
    async def transcriptions(
        file: UploadFile = File(...),
        model: str = Form("whisper-1"),
        language: str | None = Form(None),
        prompt: str | None = Form(None),
        response_format: str = Form("json"),
        temperature: float = Form(0.0),
        timestamp_granularities: list[str] = Form(default=[]),
    ) -> Response:
        del temperature  # accepted for OpenAI compatibility; providers ignore it
        try:
            fmt = ResponseFormat(response_format)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"unsupported response_format: {response_format}",
            ) from None
        audio = await file.read(settings.max_upload_bytes + 1)
        if len(audio) > settings.max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"upload exceeds {settings.max_upload_bytes} bytes",
            )
        if not audio:
            raise HTTPException(status_code=400, detail="empty audio upload")
        word_timestamps = "word" in timestamp_granularities or fmt in (
            ResponseFormat.SRT,
            ResponseFormat.VTT,
            ResponseFormat.VERBOSE_JSON,
        )
        try:
            result = await router.transcribe(
                audio=audio,
                filename=file.filename or "audio.wav",
                model_name=model,
                language=language or None,
                prompt=prompt or None,
                word_timestamps=word_timestamps,
            )
        except (ProviderRejected, ProviderCannotServe) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ProviderError as exc:
            detail: dict[str, Any] = {"error": str(exc), "reasons": [str(exc)]}
            return JSONResponse(status_code=503, content=detail)
        except RouterError as exc:
            detail: dict[str, Any] = {"error": str(exc), "reasons": list(exc.reasons)}
            return JSONResponse(status_code=503, content=detail)
        if fmt is ResponseFormat.TEXT:
            return PlainTextResponse(result.text)
        if fmt is ResponseFormat.SRT:
            return PlainTextResponse(
                format_srt(result.segments), media_type="application/x-subrip"
            )
        if fmt is ResponseFormat.VTT:
            return PlainTextResponse(
                format_vtt(result.segments), media_type="text/vtt"
            )
        return JSONResponse(
            _result_json(result, verbose=fmt is ResponseFormat.VERBOSE_JSON)
        )

    @app.get("/v1/audio/models", dependencies=[Depends(require_auth)])
    async def audio_models() -> JSONResponse:
        return JSONResponse(
            {
                "data": [
                    {
                        "id": model.id,
                        "provider": model.provider,
                        "name": model.name,
                        "languages": model.languages,
                        "commercial_rights": model.commercial_rights.value,
                        "quality_tier": model.quality_tier,
                        "word_timestamps": model.word_timestamps,
                        "description": model.description,
                    }
                    for model in router.models()
                ]
            }
        )

    @app.get("/v1/models", dependencies=[Depends(require_auth)])
    async def models() -> JSONResponse:
        ids = ["whisper-1", *[model.id for model in router.models()]]
        return JSONResponse(
            {
                "object": "list",
                "data": [
                    {"id": model_id, "object": "model", "owned_by": "free-whisper"}
                    for model_id in ids
                ],
            }
        )

    @app.get("/health")
    async def health() -> JSONResponse:
        report = await router.health()
        return JSONResponse(
            {
                "version": __version__,
                "providers": [
                    {
                        "provider": item.provider,
                        "available": item.available,
                        "configured": item.configured,
                        "detail": item.detail,
                        "quota_used_seconds": item.quota_used,
                        "quota_limit_seconds": item.quota_limit,
                        "quota_remaining_seconds": item.quota_remaining,
                        "quota_period": item.quota_period.value,
                    }
                    for item in report
                ],
            }
        )

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        report = await router.health()
        rows: list[str] = []
        for item in report:
            if item.quota_limit is None:
                quota = "unlimited"
                width = 100.0
            else:
                quota = (
                    f"{item.quota_used / 3600:.1f}h / {item.quota_limit / 3600:.1f}h"
                    f" ({item.quota_period.value})"
                )
                width = min(100.0, item.quota_used / item.quota_limit * 100)
            state = "ready" if item.available else "not configured"
            rows.append(
                "<tr>"
                f"<td>{html.escape(item.provider)}</td>"
                f"<td>{state}</td>"
                f"<td>{html.escape(item.detail)}</td>"
                f"<td>{quota}<div class='bar'><div style='width:{width:.0f}%'></div></div></td>"
                "</tr>"
            )
        body = f"""<!DOCTYPE html>
<html><head><title>free-whisper</title>
<style>body{{font-family:system-ui;margin:2rem}}table{{border-collapse:collapse}}
td,th{{border:1px solid #ccc;padding:.4rem .8rem}}.bar{{background:#eee;height:8px}}
.bar div{{background:#10a37f;height:8px}}</style></head>
<body><h1>free-whisper v{__version__}</h1>
<p>{headline_recurring_hours():.0f} free transcription hours every month
(Groq free plan, both Whisper models) + ~{headline_onetime_hours():.0f}
one-time signup-credit hours (Deepgram + AssemblyAI) + unlimited local
Whisper.</p>
<p>POST /v1/audio/transcriptions &middot; GET /v1/audio/models &middot; GET /health</p>
<table><tr><th>Provider</th><th>State</th><th>Detail</th><th>Free quota</th></tr>
{''.join(rows)}</table>
</body></html>"""
        return HTMLResponse(body)

    return app


def serve(settings: Settings, router: Router) -> None:
    error = settings.validate_bind()
    if error:
        raise SystemExit(error)
    import uvicorn

    uvicorn.run(create_app(settings, router), host=settings.host, port=settings.port)
