"""Audio duration probing for quota reservations.

The ledger reserves estimated seconds before a provider call and settles
to the actual billed duration afterwards, so the estimate only needs to
be close — but it must never wildly understate, or a request could be
admitted that the remaining allowance cannot cover. WAV durations are
exact (header arithmetic). MP3 durations are computed from frame headers
(CBR/VBR walk). Anything else falls back to a conservative 64 kbps
assumption, which overstates duration for typical speech uploads and
therefore errs on the side of protecting the allowance.
"""

from __future__ import annotations

import struct

_FALLBACK_BITS_PER_SECOND = 64_000

_MP3_BITRATES_V1_L3 = (
    0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0,
)
_MP3_BITRATES_V2_L3 = (
    0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0,
)
_MP3_SAMPLE_RATES = {
    0b00: (11025, 12000, 8000),
    0b10: (22050, 24000, 16000),
    0b11: (44100, 48000, 32000),
}


def _wav_seconds(data: bytes) -> float | None:
    if len(data) < 44 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    byte_rate: int | None = None
    data_bytes: int | None = None
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", data, offset + 4)[0]
        if chunk_id == b"fmt " and chunk_size >= 12:
            byte_rate = struct.unpack_from("<I", data, offset + 8 + 8)[0]
        elif chunk_id == b"data":
            data_bytes = min(chunk_size, len(data) - (offset + 8))
            break
        offset += 8 + chunk_size + (chunk_size % 2)
    if byte_rate and data_bytes is not None and byte_rate > 0:
        return data_bytes / byte_rate
    return None


def _mp3_seconds(data: bytes) -> float | None:
    offset = 0
    if data[:3] == b"ID3" and len(data) >= 10:
        size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        offset = 10 + size
    total_seconds = 0.0
    frames = 0
    while offset + 4 <= len(data):
        header = struct.unpack_from(">I", data, offset)[0]
        if (header >> 21) & 0x7FF != 0x7FF:
            offset += 1
            continue
        version = (header >> 19) & 0x3
        layer = (header >> 17) & 0x3
        bitrate_idx = (header >> 12) & 0xF
        sample_idx = (header >> 10) & 0x3
        padding = (header >> 9) & 0x1
        if version == 0b01 or layer != 0b01 or sample_idx == 0x3:
            offset += 1
            continue
        bitrates = _MP3_BITRATES_V1_L3 if version == 0b11 else _MP3_BITRATES_V2_L3
        bitrate_kbps = bitrates[bitrate_idx]
        if bitrate_kbps == 0:
            offset += 1
            continue
        sample_rate = _MP3_SAMPLE_RATES[version][sample_idx]
        samples_per_frame = 1152 if version == 0b11 else 576
        frame_bytes = (
            samples_per_frame * bitrate_kbps * 1000 // (8 * sample_rate) + padding
        )
        if frame_bytes <= 4:
            offset += 1
            continue
        total_seconds += samples_per_frame / sample_rate
        frames += 1
        offset += frame_bytes
    if frames == 0:
        return None
    return total_seconds


def estimate_seconds(data: bytes, filename: str = "") -> float:
    """Estimate audio duration in seconds; never returns 0 for non-empty input."""
    if not data:
        return 0.0
    for probe in (_wav_seconds, _mp3_seconds):
        seconds = probe(data)
        if seconds is not None and seconds > 0:
            return seconds
    return max(1.0, len(data) * 8 / _FALLBACK_BITS_PER_SECOND)


def billed_seconds(provider: str, actual_seconds: float) -> float:
    """Seconds a provider counts against its free allowance for one request.

    Groq counts a minimum of 10 seconds per request. Deepgram and
    AssemblyAI bill per second of processed audio with no minimum.
    """
    if provider == "groq":
        return max(10.0, actual_seconds)
    return actual_seconds
