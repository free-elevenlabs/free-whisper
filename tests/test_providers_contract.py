"""Provider response parsing against recorded-shape fixtures."""

from __future__ import annotations

from free_whisper.catalog import catalog
from free_whisper.models import TranscriptionRequest
from free_whisper.providers.assemblyai import AssemblyAIProvider
from free_whisper.providers.deepgram import DeepgramProvider
from free_whisper.providers.groq import GroqProvider


def _model(model_id: str):
    return next(m for m in catalog() if m.id == model_id)


def _request(model_id: str) -> TranscriptionRequest:
    return TranscriptionRequest(
        audio=b"fake",
        filename="a.wav",
        model=_model(model_id),
        estimated_seconds=12.0,
    )


def test_groq_verbose_json_parse() -> None:
    provider = GroqProvider("key")
    payload = {
        "text": " Hello world. ",
        "language": "english",
        "duration": 12.5,
        "segments": [
            {"start": 0.0, "end": 6.0, "text": " Hello"},
            {"start": 6.0, "end": 12.5, "text": " world."},
        ],
        "words": [{"start": 0.1, "end": 0.4, "word": "Hello"}],
    }
    result = provider._parse(_request("groq:whisper-large-v3-turbo"), payload, 5.0)
    assert result.text == "Hello world."
    assert len(result.segments) == 2
    assert result.words[0].word == "Hello"
    assert result.seconds_billed == 12.5


def test_groq_short_audio_bills_minimum() -> None:
    provider = GroqProvider("key")
    payload = {"text": "hi", "duration": 2.0, "segments": []}
    result = provider._parse(_request("groq:whisper-large-v3"), payload, 5.0)
    assert result.seconds_billed == 10.0


def test_deepgram_parse() -> None:
    provider = DeepgramProvider("key")
    payload = {
        "metadata": {"duration": 9.0},
        "results": {
            "channels": [
                {
                    "detected_language": "en",
                    "alternatives": [
                        {
                            "transcript": "Hello world.",
                            "words": [
                                {
                                    "word": "hello",
                                    "punctuated_word": "Hello",
                                    "start": 0.0,
                                    "end": 0.5,
                                }
                            ],
                        }
                    ],
                }
            ],
            "utterances": [
                {"start": 0.0, "end": 9.0, "transcript": "Hello world."}
            ],
        },
    }
    result = provider._parse(_request("deepgram:nova-3"), payload, 5.0)
    assert result.text == "Hello world."
    assert result.language == "en"
    assert result.segments[0].end == 9.0
    assert result.words[0].word == "Hello"


def test_assemblyai_parse_groups_words_into_segments() -> None:
    provider = AssemblyAIProvider("key")
    payload = {
        "text": "Hello world. Again now.",
        "audio_duration": 8,
        "language_code": "en_us",
        "words": [
            {"text": "Hello", "start": 0, "end": 400},
            {"text": "world.", "start": 400, "end": 900},
            {"text": "Again", "start": 1000, "end": 1400},
            {"text": "now.", "start": 1400, "end": 1800},
        ],
    }
    result = provider._parse(_request("assemblyai:universal-2"), payload, 5.0)
    assert result.text == "Hello world. Again now."
    assert len(result.segments) == 2
    assert result.segments[0].text == "Hello world."
    # Billed seconds are pool-scaled: 8 s at Universal-2's rate over the
    # $50/185 h pool rate (0.15 / (50/185) = 0.555).
    assert abs(result.seconds_billed - 8.0 * 0.555) < 0.01


def test_catalog_headline_math() -> None:
    from free_whisper.catalog import headline_onetime_hours, headline_recurring_hours

    assert headline_recurring_hours() == 480.0  # 2 models x 28,800 s/day x 30 days
    # Deepgram stated ~43,000 min (716.7 h) + AssemblyAI 185 h pre-recorded pool.
    assert abs(headline_onetime_hours() - 901.67) < 1.0
