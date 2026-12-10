<div align="center">

# 🎧 Free Whisper

### 480 free transcription hours every month — through one API.

**16 hours a day** across Groq's two free Whisper models, plus
**~900 one-time signup-credit hours** (Deepgram $200 + AssemblyAI $50),
plus **unlimited local Whisper** that needs no key at all — with a hard
stop that never lets a provider bill you.

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-free-elevenlabs-free-whisper-9185e921/badge.svg)](https://www.tensorblock.co/mcp/servers/github-free-elevenlabs-free-whisper-9185e921)

[![CI](https://github.com/free-elevenlabs/free-whisper/actions/workflows/ci.yml/badge.svg)](https://github.com/free-elevenlabs/free-whisper/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org)
[![OpenAI-compatible](https://img.shields.io/badge/API-OpenAI--compatible-10a37f.svg)](#openai-compatible-drop-in)
[![MCP](https://img.shields.io/badge/MCP-server-8b5cf6.svg)](#mcp-server-for-agents)

*Independent open-source project. Not affiliated with or endorsed by OpenAI, Groq, Deepgram, or AssemblyAI.*

</div>

OpenAI's Whisper API costs $0.006/minute and has no free tier. Meanwhile Groq
publishes **16 free hours of Whisper every day** (8 h/day on each of its two
Whisper models), Deepgram hands new accounts a **$200 credit** (~43,000
minutes), AssemblyAI hands out a **$50 credit pool** (185 hours of
pre-recorded transcription) — and the same Whisper models run unlimited on
your own CPU. The catch: four providers, four APIs, four quota systems, and
two of them start billing your card the moment the credit runs out.

**Free Whisper is the router.** One OpenAI-compatible
`/v1/audio/transcriptions` endpoint in front of all of it: quota-aware
rotation across *your own* free accounts, quality-ordered failover, timed
segments and subtitles in every format, and a commercial-rights label on
every response — so you always know what you're allowed to ship.

## ⚡ 60-second start (zero keys)

```bash
uv tool install "free-whisper[local] @ git+https://github.com/free-elevenlabs/free-whisper"
free-whisper transcribe talk.mp3
```

That already works: local faster-whisper needs no account and no key, and
your audio never leaves the machine. Start the server and every OpenAI-SDK
app you own can transcribe:

```bash
free-whisper serve        # http://127.0.0.1:8791
```

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8791/v1", api_key="unused")
with open("talk.mp3", "rb") as audio:
    transcript = client.audio.transcriptions.create(
        model="whisper-1", file=audio, response_format="srt",
    )
print(transcript)  # timed subtitles, for free
```

Unlock the cloud tiers with one env var each (your own free accounts — see
[provider setup](docs/providers.md)):

```bash
export GROQ_API_KEY=...        # free plan: 16 h/day across both models, no card
export DEEPGRAM_API_KEY=...    # $200 signup credit (one-time)
export ASSEMBLYAI_API_KEY=...  # $50 starter credit (one-time, 185 h pre-recorded)
free-whisper serve
```

## 💰 The free supply, honestly labeled

Every number below was verified against the provider's own pricing or
rate-limit pages on 2026-12-09. Details and sources:
[docs/providers.md](docs/providers.md).

| Provider | Free allowance | Recurring? | Commercial use | Key needed |
|---|---|---|---|---|
| **Groq Whisper** (large-v3 + turbo) | 28,800 audio s/day **per model** (16 h/day across both), 7,200 s/hour per model, 20 req/min, 25 MB/file | ✅ daily, per model & per org | ✅ allowed | free account, no card |
| **Deepgram Nova-3** | $200 credit at signup ≈ 43,000 min (~716 h) | ❌ one-time signup credit | ✅ allowed | free account, no card |
| **AssemblyAI** (Universal-2 / STT-3.7) | $50 credit pool = 185 h pre-recorded (or 333 h streaming) | ❌ one-time starter credit | ✅ allowed | free account, no card |
| **Local faster-whisper** | unlimited | ✅ forever | ✅ allowed (MIT weights) | none |

**The math, kept separate because recurring and one-time are different
things:** Groq's two models alternate to **480 hours/month recurring**.
Deepgram + AssemblyAI add **~900 one-time hours** (716 + 185). Local
Whisper is the floor that never runs out. Groq limits are per model and
per organization — extra API keys in the same org do **not** multiply
quota, and this router never pretends otherwise; your console Limits
page is authoritative for your org's exact numbers.

⚠️ **The catch we protect you from:** Deepgram and AssemblyAI credits are
finite — after they run out, both bill pay-as-you-go. Free Whisper's quota
ledger tracks every billed second against each allowance and **hard-stops
before the credit is spent**, failing over to the next provider (ultimately
local Whisper) instead of spending your money. Groq's free plan is
rate-limited rather than billed; the ledger enforces its daily cap the
same way, including Groq's 10-second minimum per request.

## ✨ Features

- **OpenAI-compatible** `POST /v1/audio/transcriptions` — multipart upload,
  `json` / `text` / `srt` / `vtt` / `verbose_json` with segment and word
  timestamps. Existing OpenAI SDK code works by changing `base_url`.
- **Quota-aware routing** — quality-ordered failover across your free
  accounts; explicit model ids are honored strictly, `whisper-1` routes
  automatically.
- **Commercial-rights label on every response** — provider, model, billed
  seconds, and rights status ride along in `free_whisper` metadata.
- **Subtitles built in** — SRT/VTT rendered from timed segments, speaker
  labels preserved where the provider reports them.
- **MCP server for agents** — `transcribe`, `list_models`, `quota_status`
  over stdio.
- **Safe by default** — loopback-only bind, API key required for
  non-loopback, upload size caps, keys never logged, audio never written
  to disk by the server.

## 🔌 OpenAI-compatible drop-in

```bash
curl http://127.0.0.1:8791/v1/audio/transcriptions \
  -F file=@talk.mp3 -F model=whisper-1 -F response_format=verbose_json
```

Models: `whisper-1` (auto-route), `groq:whisper-large-v3-turbo`,
`groq:whisper-large-v3`, `deepgram:nova-3`, `deepgram:nova-3-multi`,
`assemblyai:universal-2`, `assemblyai:assemblyai-stt-3-7`,
`local:large-v3`, `local:small`, `local:base`, `local:tiny`.
Full catalog with rights labels: `GET /v1/audio/models` or
`free-whisper models`.

## 🤖 MCP server for agents

```bash
uv tool install "free-whisper[mcp] @ git+https://github.com/free-elevenlabs/free-whisper"
free-whisper mcp
```

Tools: `transcribe` (base64 audio → text + segments + optional SRT/VTT),
`list_models`, `quota_status`.

[![free-elevenlabs/free-whisper MCP server](https://glama.ai/mcp/servers/free-elevenlabs/free-whisper/badges/score.svg)](https://glama.ai/mcp/servers/free-elevenlabs/free-whisper)

Browse this server's tools and quality score on its [Glama listing](https://glama.ai/mcp/servers/free-elevenlabs/free-whisper), or test it online with the [MCP Inspector](https://glama.ai/mcp/inspector) before installing.

## 🖥️ CLI

```bash
free-whisper transcribe interview.wav --format srt -o interview.srt
free-whisper transcribe lecture.mp3 --model groq:whisper-large-v3 --language en
free-whisper models
free-whisper status
```

## ⚙️ Configuration

| Env var | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq free-plan key |
| `DEEPGRAM_API_KEY` | Deepgram key ($200 credit) |
| `ASSEMBLYAI_API_KEY` | AssemblyAI key ($50 credit) |
| `FREE_WHISPER_LOCAL_MODEL` | Local model size (default `base`) |
| `FREE_WHISPER_PROVIDER_ORDER` | Failover order, comma-separated |
| `FREE_WHISPER_API_KEY` | Server API key (required for non-loopback binds) |
| `FREE_WHISPER_HOST` / `FREE_WHISPER_PORT` | Bind address (default `127.0.0.1:8791`) |
| `FREE_WHISPER_MAX_UPLOAD_BYTES` | Upload cap (default 100 MB) |
| `FREE_WHISPER_QUOTA_FILE` | Quota ledger path |
| `FREE_WHISPER_MODEL_DIR` | Local model cache directory |

## 🚧 Honest limitations

- **Credits are not subscriptions.** Deepgram's $200 and AssemblyAI's $50
  are one-time signup credits (AssemblyAI's pool is 185 h pre-recorded;
  the 333 h figure is streaming, which this file-transcription router
  does not use). When they're spent, the ledger stops routing to them —
  Groq's daily allowance and local Whisper carry on.
- **Groq free-plan files cap at 25 MB** and count a 10-second minimum per
  request; the router accounts for both and routes larger files to
  Deepgram/AssemblyAI/local automatically. Groq limits are per model
  and per organization: the router alternates the two Whisper models to
  use both allowances, and extra API keys would not multiply them.
- **Local quality depends on model size and your CPU.** `base` is fast;
  `large-v3` is the accuracy option and wants a few GB of RAM.
- **No streaming.** This release transcribes uploaded files; live
  streaming is out of scope for v0.1.0.
- **Quota tracking is local.** The ledger counts what *this* router
  spends. Usage from other tools on the same provider account is not
  visible to it — keep one router per account for exact accounting.

## 🤝 Companion project

Free Whisper is the speech-to-text companion of
[**Free ElevenLabs**](https://github.com/free-elevenlabs/free-elevenlabs),
the free text-to-speech router (5.5M free characters/month). Together they
close the loop: transcribe with one, narrate with the other, pay for
neither.

## 📄 License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Transcription
output rights depend on the provider that produced it; every response
carries its rights label.
