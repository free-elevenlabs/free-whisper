"""Subtitle rendering from timed transcript segments."""

from __future__ import annotations

from free_whisper.models import Segment


def _srt_time(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _vtt_time(seconds: float) -> str:
    return _srt_time(seconds).replace(",", ".")


def format_srt(segments: tuple[Segment, ...]) -> str:
    blocks: list[str] = []
    for index, segment in enumerate(segments, start=1):
        text = segment.text.strip()
        if segment.speaker:
            text = f"{segment.speaker}: {text}"
        blocks.append(
            f"{index}\n{_srt_time(segment.start)} --> {_srt_time(segment.end)}\n{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(segments: tuple[Segment, ...]) -> str:
    blocks: list[str] = []
    for segment in segments:
        text = segment.text.strip()
        if segment.speaker:
            text = f"<v {segment.speaker}>{text}</v>"
        blocks.append(
            f"{_vtt_time(segment.start)} --> {_vtt_time(segment.end)}\n{text}"
        )
    return "WEBVTT\n\n" + "\n\n".join(blocks) + ("\n" if blocks else "")
