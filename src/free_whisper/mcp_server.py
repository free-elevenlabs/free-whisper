"""MCP server: free transcription for agents.

Exposes three tools over stdio:
- transcribe(audio_base64, filename?, model?, language?, subtitles?)
    -> transcript text + timed segments (+ SRT/VTT on request)
- list_models()   -> unified catalog with commercial-rights labels
- quota_status()  -> provider health + remaining free quota

Requires the `mcp` extra: `uv tool install "free-whisper[mcp]"`.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any, Protocol, cast

from free_whisper.app import build_router
from free_whisper.config import Settings
from free_whisper.router import RouterError
from free_whisper.subtitles import format_srt, format_vtt


class _McpServer(Protocol):
    """Minimal surface shared by mcp 2.x MCPServer and mcp 1.x FastMCP."""

    def tool(self) -> Callable[[Callable[..., Any]], Callable[..., Any]]: ...

    def run(self) -> None: ...


def _server_class() -> Callable[[str], _McpServer]:
    try:
        from mcp.server.mcpserver import MCPServer

        return cast("Callable[[str], _McpServer]", MCPServer)
    except ImportError:
        try:
            import importlib

            module = importlib.import_module("mcp.server.fastmcp")
            return cast("Callable[[str], _McpServer]", module.FastMCP)
        except (ImportError, AttributeError) as exc:
            raise SystemExit(
                'MCP support needs the mcp extra: uv tool install "free-whisper[mcp]"'
            ) from exc


def run_mcp() -> None:
    settings = Settings.from_env()
    router = build_router(settings)
    server = _server_class()("free-whisper")

    @server.tool()
    async def transcribe(
        audio_base64: str,
        filename: str = "audio.wav",
        model: str = "whisper-1",
        language: str = "",
        subtitles: bool = False,
    ) -> dict[str, Any]:
        """Transcribe audio (base64) using free STT supply.

        Returns the transcript, timed segments, the provider and model
        used, and the commercial-rights label of the output. Set
        subtitles=true to also get SRT and VTT renderings.
        """
        try:
            audio = base64.b64decode(audio_base64, validate=True)
        except Exception as exc:
            return {"error": f"invalid base64 audio: {exc}"}
        if len(audio) > settings.max_upload_bytes:
            return {"error": f"audio exceeds {settings.max_upload_bytes} bytes"}
        try:
            result = await router.transcribe(
                audio=audio,
                filename=filename,
                model_name=model,
                language=language or None,
                word_timestamps=subtitles,
            )
        except RouterError as exc:
            return {"error": str(exc), "reasons": list(exc.reasons)}
        payload: dict[str, Any] = {
            "text": result.text,
            "language": result.language,
            "duration_seconds": result.duration_seconds,
            "segments": [
                {"start": s.start, "end": s.end, "text": s.text}
                for s in result.segments
            ],
            "provider": result.provider,
            "model": result.model_id,
            "commercial_rights": result.commercial_rights.value,
            "seconds_billed": result.seconds_billed,
            "fell_back_from": list(result.fell_back_from),
        }
        if subtitles:
            payload["srt"] = format_srt(result.segments)
            payload["vtt"] = format_vtt(result.segments)
        return payload

    @server.tool()
    async def list_models() -> dict[str, Any]:
        """List transcription models with commercial-rights labels."""
        return {
            "models": [
                {
                    "id": model.id,
                    "provider": model.provider,
                    "name": model.name,
                    "languages": model.languages,
                    "commercial_rights": model.commercial_rights.value,
                    "quality_tier": model.quality_tier,
                    "description": model.description,
                }
                for model in router.models()
            ]
        }

    @server.tool()
    async def quota_status() -> dict[str, Any]:
        """Provider health and remaining free transcription quota."""
        report = await router.health()
        return {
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
            ]
        }

    server.run()
