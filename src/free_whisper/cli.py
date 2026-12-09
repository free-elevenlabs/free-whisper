"""Command-line interface.

    free-whisper serve                    # OpenAI-compatible server on 127.0.0.1:8791
    free-whisper transcribe talk.mp3      # one-command transcription
    free-whisper transcribe talk.mp3 --format srt -o talk.srt
    free-whisper models                   # unified model catalog
    free-whisper status                   # provider health + quota
    free-whisper mcp                      # MCP server for agents
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

from free_whisper import __version__
from free_whisper.app import build_router
from free_whisper.config import Settings
from free_whisper.models import ResponseFormat
from free_whisper.router import Router, RouterError
from free_whisper.server import serve as serve_http
from free_whisper.subtitles import format_srt, format_vtt

app = typer.Typer(help="Free speech-to-text router: one API over every free transcription supply.")


def _router() -> tuple[Settings, Router]:
    settings = Settings.from_env()
    return settings, build_router(settings)


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Bind host (default 127.0.0.1)")] = "",
    port: Annotated[int, typer.Option(help="Bind port")] = 0,
) -> None:
    """Run the OpenAI-compatible transcription server."""
    settings = Settings.from_env()
    if host:
        settings = replace(settings, host=host)
    if port:
        settings = replace(settings, port=port)
    router = build_router(settings)
    typer.echo(f"free-whisper v{__version__} on http://{settings.host}:{settings.port}")
    typer.echo("POST /v1/audio/transcriptions · GET /v1/audio/models · GET /health")
    serve_http(settings, router)


@app.command()
def transcribe(
    audio_file: Annotated[Path, typer.Argument(help="Audio file to transcribe")],
    model: Annotated[str, typer.Option(help="Model id or whisper-1 for auto-routing")] = "whisper-1",
    language: Annotated[str, typer.Option(help="Language code (e.g. en, vi); empty = auto-detect")] = "",
    format: Annotated[str, typer.Option(help="Output format: text, json, srt, vtt, verbose_json")] = "text",
    output: Annotated[Path | None, typer.Option("-o", "--output", help="Write output to this file")] = None,
) -> None:
    """Transcribe an audio file with free supply."""
    try:
        fmt = ResponseFormat(format)
    except ValueError:
        typer.echo(f"unsupported format: {format}", err=True)
        raise typer.Exit(code=2) from None
    if not audio_file.exists():
        typer.echo(f"no such file: {audio_file}", err=True)
        raise typer.Exit(code=2)
    _settings, router = _router()
    try:
        result = asyncio.run(
            router.transcribe(
                audio=audio_file.read_bytes(),
                filename=audio_file.name,
                model_name=model,
                language=language or None,
                word_timestamps=fmt in (ResponseFormat.SRT, ResponseFormat.VTT, ResponseFormat.VERBOSE_JSON),
            )
        )
    except RouterError as exc:
        typer.echo(f"transcription failed: {exc}", err=True)
        for reason in exc.reasons:
            typer.echo(f"  - {reason}", err=True)
        raise typer.Exit(code=1) from None
    if fmt is ResponseFormat.SRT:
        rendered = format_srt(result.segments)
    elif fmt is ResponseFormat.VTT:
        rendered = format_vtt(result.segments)
    elif fmt is ResponseFormat.TEXT:
        rendered = result.text
    else:
        import json

        payload: dict[str, object] = {"text": result.text}
        if fmt is ResponseFormat.VERBOSE_JSON:
            payload["language"] = result.language
            payload["duration"] = result.duration_seconds
            payload["segments"] = [
                {"id": i, "start": s.start, "end": s.end, "text": s.text}
                for i, s in enumerate(result.segments)
            ]
        rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output is not None:
        output.write_text(rendered, encoding="utf-8")
        typer.echo(
            f"wrote {output} via {result.provider} ({result.model_id}, "
            f"{result.seconds_billed:.1f}s billed, rights: {result.commercial_rights.value})",
            err=True,
        )
    else:
        typer.echo(rendered)


@app.command()
def models() -> None:
    """List the unified model catalog."""
    _settings, router = _router()
    for model in router.models():
        typer.echo(
            f"{model.id:36s} tier {model.quality_tier}  "
            f"rights={model.commercial_rights.value:12s} {model.name}"
        )


@app.command()
def status() -> None:
    """Show provider health and remaining free quota."""
    _settings, router = _router()
    report = asyncio.run(router.health())
    for item in report:
        if item.quota_limit is None:
            quota = "unlimited"
        else:
            quota = (
                f"{item.quota_used / 3600:.2f}h used / "
                f"{item.quota_limit / 3600:.1f}h ({item.quota_period.value})"
            )
        state = "ready" if item.available else "not configured"
        typer.echo(f"{item.provider:12s} {state:15s} {quota:38s} {item.detail}")


@app.command()
def mcp() -> None:
    """Run the MCP server (stdio) for agents."""
    from free_whisper.mcp_server import run_mcp

    run_mcp()


@app.command()
def version() -> None:
    """Print the free-whisper version."""
    typer.echo(f"free-whisper {__version__}")


def main() -> None:
    app()


if __name__ == "__main__":
    sys.exit(main())
