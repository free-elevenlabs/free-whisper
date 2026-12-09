"""Regression 003: headline hours must separate recurring from one-time.

Bug class: the launch headline summed Deepgram's ~716 h one-time
credit with AssemblyAI's 333 h *streaming* figure to claim "~1,050
hours of signup credits" for a file-transcription product, and quoted
Groq at one model's 240 h/month. AssemblyAI's $50 pool is 185 h
pre-recorded OR 333 h streaming; the honest one-time total is ~900 h.
Groq's limits are per model, so with router alternation the honest
recurring figure is 480 h/month. Summing recurring and one-time
hours into one number, or quoting the streaming figure for file
transcription, repeats the free-elevenlabs v0.2.2 Azure F0 mislabel
defect class: numbers a reader cannot actually obtain.

Failing behavior (pre-fix): headline_onetime_hours() ≈ 1,050 and
headline_recurring_hours() == 240.
Fix: one-time = Deepgram stated 43,000 min + AssemblyAI 185 h pool
≈ 902 h; recurring = 2 models x 28,800 s/day x 30 days = 480 h.

Teeth: restoring the 333 h streaming valuation or single-model Groq
math makes these assertions fail.
"""

from __future__ import annotations

from free_whisper.catalog import headline_onetime_hours, headline_recurring_hours


def test_headline_hours_are_honest_and_separate() -> None:
    assert headline_recurring_hours() == 480.0
    onetime = headline_onetime_hours()
    assert 900.0 < onetime < 905.0
    # The defective pre-fix figure must never come back.
    assert onetime < 1000.0
