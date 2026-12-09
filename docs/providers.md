# Provider setup and verified free allowances

All figures verified against each provider's own pricing or rate-limit
pages on 2026-12-09. Providers change terms; the console limits page of
your own account is authoritative.

## Groq (recurring free plan)

- **Allowance:** whisper-large-v3 AND whisper-large-v3-turbo EACH get
  20 requests/minute, 2,000 requests/day, 7,200 audio seconds/hour,
  28,800 audio seconds/day (8 hours/day per model), 25 MB maximum file
  size, 10-second minimum counted per request. Limits are **per model
  and per organization** — extra API keys in the same organization do
  not multiply quota. No card required for the free plan. Your
  organization's console Limits page (console.groq.com/settings/limits)
  is authoritative for its exact numbers.
- **Router behavior:** free-whisper alternates the two models, each
  with its own hourly and daily ledger buckets, for up to 57,600 audio
  seconds/day (16 h/day, ~480 h/month recurring). Files over the 25 MB
  free-plan cap route to Deepgram/AssemblyAI/local instead.
- **Setup:** create a free account at console.groq.com, create an API
  key, set `GROQ_API_KEY`.
- **Billing behavior:** the free plan is rate-limited (HTTP 429 past
  the limits), not billed. The ledger enforces the hourly and daily
  caps locally and fails over on 429.
- **Commercial use:** transcripts produced through your Groq account
  are yours to use commercially under Groq's terms.
- **Sources:** Groq rate-limit documentation (Free Plan Limits tab),
  Groq speech-to-text documentation, Groq models page pricing
  (turbo $0.04/audio hour, large-v3 $0.111/audio hour on paid plans).

## Deepgram (one-time $200 signup credit)

- **Allowance:** $200 free credit at signup, per Deepgram's pricing
  page (the page states no expiration; re-verify at signup). No card
  required. Deepgram states the credit covers roughly 43,000 minutes
  (over 700 hours) of Nova-3 transcription. Nova-3 pre-recorded list
  price is $0.0043/min; multilingual $0.0052/min.
- **Setup:** create an account at deepgram.com, create an API key, set
  `DEEPGRAM_API_KEY`.
- **Billing behavior:** after the credit, Deepgram bills pay-as-you-go
  per second of audio. The ledger tracks the credit in seconds
  (43,000 × 60 for Nova-3 monolingual, rate-derived for multilingual)
  and hard-stops before it is spent. Note Deepgram enables credit
  auto-reload by default on paid balances; with no payment method on
  file there is nothing to charge, and the ledger stops first anyway.
- **Commercial use:** allowed under Deepgram's standard terms.
- **Sources:** Deepgram pricing page (Pay As You Go $200 credit,
  Nova-3 rates, "$200 covers roughly 43,000 minutes" FAQ).

## AssemblyAI (one-time $50 starter credit)

- **Allowance:** $50 starter credit pool for new accounts, no card:
  up to 185 hours of pre-recorded transcription OR up to 333 hours of
  streaming. free-whisper transcribes files, so its honest figure is
  the 185-hour pre-recorded pool. Universal-2 list price is
  $0.15/audio hour; STT-3.7 is $0.21/audio hour. Free accounts run 5
  concurrent pre-recorded transcriptions.
- **Setup:** create an account at assemblyai.com, copy the API key,
  set `ASSEMBLYAI_API_KEY`.
- **Billing behavior:** after the credit, AssemblyAI bills
  pay-as-you-go per audio hour, prorated to the second. The ledger
  tracks the credit in seconds at each model's rate and hard-stops
  before it is spent.
- **Commercial use:** allowed under AssemblyAI's standard terms.
- **Sources:** AssemblyAI pricing page and pricing guide
  (Universal-2 $0.15/hr, STT-3.7 $0.21/hr, $50 free credits).

## Local faster-whisper (unlimited)

- **Allowance:** unlimited. OpenAI's Whisper weights are MIT-licensed;
  faster-whisper runs them locally via CTranslate2.
- **Setup:** `uv tool install "free-whisper[local] @ git+https://github.com/free-elevenlabs/free-whisper"`.
  Models (tiny/base/small/medium/large-v3) download on first use.
- **Billing behavior:** none. Audio never leaves the machine.
- **Commercial use:** allowed (MIT-licensed weights and runtime).

## How the ledger values credits

Credits are dollars; the ledger counts seconds. Deepgram models value
the $200 credit at their list rates, except Nova-3 monolingual, which
uses Deepgram's own stated 43,000-minute figure (the raw rate
division, 46,511 minutes, would overstate the credit and risk
admitting billable usage). AssemblyAI models share one pool bucket
denominated at the stated 185-hour pre-recorded figure; each model's
billed seconds are scaled by its list rate over the pool's implied
rate ($50 / 185 h), so combined spend across models never exceeds the
$50 pool. Reservations use a duration estimate (exact for WAV,
frame-walked for MP3, conservative fallback otherwise) and settle to
the provider's actual billed seconds after each call. Groq
reservations include its 10-second per-request minimum and are
checked against both the hourly (7,200 s) and daily (28,800 s)
per-model buckets atomically.
