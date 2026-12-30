# Aksara Voice

[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

**Docs:** [FAQ](FAQ.md) · [AGENTS.md](AGENTS.md) · [CHANGELOG](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

**A bilingual (Bahasa Indonesia / English) AI phone receptionist for Indonesian
small businesses (UMKM), built on Twilio ConversationRelay.**

Built for the **Twilio Voice AI Hackathon — Track 1: The Voice AI Agent**.
Aksara is built to answer a Twilio phone number via ConversationRelay and greets callers in Indonesian (English
welcome included), and handles the calls a small warung, café, salon, or clinic
actually gets: *opening hours, prices & services, table reservations, and
"let me talk to a human"* — with per-call memory, a DTMF menu, mid-call
language switching, human handoff, and a structured call summary after every
call.

The demo business is "Warung Aksara"; name, hours, and escalation number are
environment variables, so any UMKM can rebrand it in minutes.

## Why ConversationRelay

ConversationRelay is the primary, hackathon-qualifying path: Twilio runs the
real-time speech-to-text and text-to-speech pipeline and streams structured
JSON messages to this app over a WebSocket; the app only does conversation
logic. That gives natural barge-in/interruption handling and low latency
without us touching raw audio.

```text
Caller ──PSTN──▶ Twilio number ──POST /voice/incoming──▶ Aksara (FastAPI)
                     │                                        │
                     │◀── TwiML <Connect><ConversationRelay> ─┘
                     │
                     └── wss://…/ws  (JSON) ──▶ RelayHandler ──▶ Receptionist brain
                          setup / prompt / dtmf / interrupt        │
                          text tokens / language / end  ◀──────────┘
                     │
                     └── POST /voice/connect-action (HandoffData)
                              └─▶ <Dial> human  /  Gather fallback / hangup
```

Protocol details (message shapes, `welcomeGreeting`, `<Language>` children,
`end` + `handoffData`, language switching) follow Twilio's official docs:

- TwiML noun: <https://www.twilio.com/docs/voice/twiml/connect/conversationrelay>
- WebSocket messages: <https://www.twilio.com/docs/voice/conversationrelay/websocket-messages>
- Onboarding / signature validation: <https://www.twilio.com/docs/voice/conversationrelay/onboarding>
- Voice configuration (incl. the default `id-ID` ElevenLabs voice):
  <https://www.twilio.com/docs/voice/conversationrelay/voice-configuration>

> Note: an older Twilio tutorial calls the end-of-session message
> `end-session`; the current WebSocket-messages reference specifies
> `{"type": "end", "handoffData": …}`, which is what this app sends.

## Features

- **ConversationRelay first** — `POST /voice/incoming` returns
  `<Connect action="…/voice/connect-action"><ConversationRelay url="wss://…/ws"
  language="id-ID" welcomeGreeting="…" dtmfDetection="true" …>` with `id-ID`
  and `en-US` `<Language>` children (ElevenLabs TTS + Deepgram STT defaults
  from Twilio's voice docs).
- **WebSocket handler** (`/ws`) — `setup` / `prompt` (partial prompts ignored
  until `last=true`) / `dtmf` / `interrupt` / `info` / `error` in;
  sentence-streamed `text` tokens with `lang`, `language` switch messages,
  and `end` with JSON `handoffData` out.
- **Bilingual brain** — Indonesian-first with automatic English detection and
  mid-call switching (STT + TTS). Optional Twilio automatic language
  detection via `CR_TRANSCRIPTION_LANGUAGE=multi`.
- **Intents** — greeting, opening hours, prices/services, multi-turn
  reservation (name → day/time → party size, with reprompts), human
  escalation, thanks, goodbye, and a helpful menu for anything unknown.
- **DTMF menu** — 1 = hours, 2 = prices, 3 = reservation, 0 = human
  (announced in the welcome greeting; digits also answer party size).
- **Per-CallSid memory + call summary** — turns, intents, reservation,
  escalation flag, and a human-readable summary (`GET /calls/{call_sid}`).
- **Human handoff** — escalation ends the relay session with
  `handoffData`; the `<Connect>` action callback `<Dial>`s
  `ESCALATION_NUMBER`, or records a callback request if none is set.
  If a relay session fails, the callback falls back to the Gather flow so
  the caller is never dropped silently.
- **Optional LLM** — any OpenAI-compatible endpoint (`LLM_API_KEY`,
  `LLM_BASE_URL`, `LLM_MODEL`) answers *open-ended* utterances only.
  Known intents are always rule-based, and any LLM error falls back to the
  rule-based menu. **No key = fully offline agent.**
- **Fallbacks for local demo** — TwiML `<Gather input="speech">` endpoints,
  a JSON simulator (`POST /simulate`, no Twilio needed), and a batik-kawung /
  wayang-gunungan demo page (inline CSS/SVG, zero external assets) with
  browser text-to-speech.

## Quick start (local, no Twilio, no keys)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn main:app --port 8000
```

Then open <http://localhost:8000/> for the demo page, or simulate a call:

```bash
# greeting (omit "message" on the first call)
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-1"}'

# Indonesian reservation flow — keep the same call_sid
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-1","message":"Saya mau reservasi meja"}'
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-1","message":"Budi"}'
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-1","message":"Besok jam tujuh malam"}'
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-1","message":"4 orang"}'

# English works too, and the summary is always available
curl -s localhost:8000/simulate -H 'Content-Type: application/json' \
  -d '{"call_sid":"demo-2","message":"What are your opening hours?"}'
curl -s localhost:8000/calls/demo-1
curl -s localhost:8000/health
```

## Connect a real Twilio number (ConversationRelay)

1. **Twilio account + ConversationRelay onboarding.** ConversationRelay is
   not available on trial accounts; complete the onboarding in the Twilio
   Console (accept the Predictive/Generative AI addendum under Voice
   settings) per the onboarding guide linked above, and get a
   voice-capable phone number.
2. **Deploy this app somewhere public with HTTPS/WSS** (any host or tunnel).
   Set `PUBLIC_BASE_URL=https://your-host.example.com` so the TwiML points
   at `wss://your-host.example.com/ws` and the connect-action callback.
   (For local testing, expose port 8000 with a tunnel and use its HTTPS URL.)
3. **Point the number at the webhook.** In the Twilio Console, open the
   number's Voice configuration, set *A call comes in* → Webhook →
   `https://your-host.example.com/voice/incoming`, HTTP POST. Optionally set
   the status callback to `https://your-host.example.com/voice/status`.
4. **Call the number.** You should hear the bilingual welcome greeting;
   ask for hours/prices, book a table, press 0–3, interrupt mid-sentence,
   or switch to English — the agent follows.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/voice/incoming` | **Primary:** ConversationRelay TwiML |
| WS | `/ws` | ConversationRelay JSON protocol |
| POST | `/voice/connect-action` | `<Connect>` action: handoff Dial / fallback |
| POST | `/voice/gather/incoming` | Fallback: `<Gather>` greeting |
| POST | `/voice/gather/respond` | Fallback: `<Gather>` speech turn |
| POST | `/voice/status` | Status callback → call summary |
| POST | `/simulate` | JSON simulator (no Twilio) |
| GET | `/calls/{call_sid}` | Per-call summary |
| POST | `/calls/{call_sid}/reset` | Forget a call session |
| GET | `/health` | Health + active path |
| GET | `/` | Demo page (batik/wayang, no external assets) |

## Configuration

Copy `.env.example` and set what you need. Everything has a working default;
the agent runs with **zero** environment variables for local demo.

| Variable | Default | Meaning |
|---|---|---|
| `PUBLIC_BASE_URL` | *(request host)* | Public HTTPS base; builds `wss://…/ws` + action URL |
| `CONVERSATION_RELAY_WS_URL` | *(derived)* | Explicit WebSocket URL override |
| `BUSINESS_NAME` | `Warung Aksara` | Spoken business name |
| `BUSINESS_HOURS_ID` / `_EN` | 08.00–22.00 WIB daily | Spoken opening hours |
| `ESCALATION_NUMBER` | *(empty)* | E.164 human number to `<Dial>`; empty = callback note |
| `CR_TTS_PROVIDER` | `ElevenLabs` | ConversationRelay TTS provider |
| `CR_VOICE_ID` / `CR_VOICE_EN` | Twilio `id-ID` / `en-US` defaults | ElevenLabs voice IDs |
| `CR_TRANSCRIPTION_PROVIDER` | `Deepgram` | ConversationRelay STT provider |
| `CR_SPEECH_MODEL` | `nova-3-general` | STT model |
| `CR_TRANSCRIPTION_LANGUAGE` | *(empty)* | `multi` = Twilio auto language detection |
| `LLM_API_KEY` | *(empty)* | Enables optional LLM for open-ended utterances |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `LLM_MODEL` | `gpt-4o-mini` | Model name |
| `TWILIO_VALIDATE_SIGNATURE` | `false` | Validate `X-Twilio-Signature` on webhooks |
| `TWILIO_AUTH_TOKEN` | *(empty)* | Required when validation is on |
| `PORT` | `8000` | Listen port (`python main.py`) |

## Tests

28 tests, fully offline (no keys, no network): bilingual intent/language
detection, reservation flows in both languages, escalation interrupting a
flow, per-CallSid memory isolation, ConversationRelay TwiML shape, the
WebSocket protocol (setup/prompt/partial/dtmf/interrupt/language-switch/
end-handoff using Twilio's documented example payloads), Gather fallback,
connect-action handoff, simulator + summary, and mocked-LLM fallback.

```bash
.venv/bin/python -m pytest tests/ -v
```

## Project layout

```text
main.py               FastAPI app: relay TwiML, /ws, handoff, fallbacks, demo
aksara/agent.py       Bilingual receptionist brain + per-CallSid memory
aksara/relay.py       ConversationRelay WebSocket protocol handler
aksara/twiml.py       TwiML builders (ConversationRelay, Gather, Dial, Hangup)
aksara/llm.py         Optional OpenAI-compatible LLM with rule fallback
static/index.html     Batik/wayang demo page (no external assets)
tests/                pytest suite (offline)
```

## Limitations & production notes

- Sessions are in-memory (per process). For production, move the session
  store to Redis and run a single relay process per call or sticky routing.
- Reservations are recorded in the call summary only; wire
  `Receptionist.handle` results to your booking system / spreadsheet / POS.
- Enable `TWILIO_VALIDATE_SIGNATURE=true` in production; also validate the
  `X-Twilio-Signature` header on the WebSocket handshake per Twilio's
  onboarding guide.
- Prices/hours are demo data in `aksara/agent.py` (`DEFAULT_SERVICES`) —
  replace with the business's real menu.

## License

MIT — see [LICENSE](LICENSE).

**Docs:** [Development guide](docs/DEVELOPMENT.md)

**Docs:** [Troubleshooting](docs/TROUBLESHOOTING.md)
