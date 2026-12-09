"""Subtitle rendering."""

from __future__ import annotations

from free_whisper.models import Segment
from free_whisper.subtitles import format_srt, format_vtt

SEGMENTS = (
    Segment(start=0.0, end=1.5, text="Hello world."),
    Segment(start=3661.25, end=3662.0, text="Second cue.", speaker="Speaker 1"),
)


def test_srt_format() -> None:
    srt = format_srt(SEGMENTS)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nHello world.")
    assert "2\n01:01:01,250 --> 01:01:02,000\nSpeaker 1: Second cue." in srt


def test_vtt_format() -> None:
    vtt = format_vtt(SEGMENTS)
    assert vtt.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nHello world.")
    assert "<v Speaker 1>Second cue.</v>" in vtt


def test_empty_segments() -> None:
    assert format_srt(()) == ""
    assert format_vtt(()) == "WEBVTT\n\n"
