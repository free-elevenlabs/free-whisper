# Changelog

All user-visible changes to free-whisper are recorded here, newest first.

## 0.1.1 — 2026-12-09

- Fix: the `local` extra now pins `av>=12,<19`. PyAV 19 removed the
  `metadata_errors` keyword that faster-whisper's audio decode passes
  to `av.open`, which made every local transcription fail with a
  `TypeError` on a fresh install. Verified end-to-end on the demo
  clip (`examples/demo-speech.mp3`, local `base` model); the real
  transcript and SRT ship in `examples/`.

## 0.1.0 — 2026-12-09

Initial release.

- OpenAI-compatible `POST /v1/audio/transcriptions` (multipart upload;
  `json`, `text`, `srt`, `vtt`, `verbose_json` with segment and word
  timestamps).
- Providers: Groq hosted Whisper (free plan, 28,800 audio s/day per
  model across two models, alternated by the router), Deepgram Nova-3
  ($200 signup credit), AssemblyAI Universal-2 and STT-3.7 ($50
  starter credit pool, 185 h pre-recorded), and local faster-whisper
  (unlimited, no key).
- Quota ledger with hard stops at each free allowance: per-model
  hourly + daily buckets for Groq (including its 10-second
  per-request minimum), lifetime credit buckets for Deepgram and
  AssemblyAI (Deepgram Nova-3 uses Deepgram's stated 43,000-minute
  figure; AssemblyAI models share the 185 h pre-recorded pool with
  rate-scaled spend). Reservations settle to actual billed seconds.
- Quality-ordered failover for auto model names (`whisper-1`);
  explicit model ids are honored strictly.
- Commercial-rights label, provider, model, and billed seconds on
  every response.
- CLI: `serve`, `transcribe`, `models`, `status`, `mcp`, `version`.
- MCP server: `transcribe`, `list_models`, `quota_status`.
- Loopback-only default bind; non-loopback binds require an API key;
  upload size caps; keys never logged.
