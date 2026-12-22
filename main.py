"""Aksara Voice — FastAPI app.

Primary path (Twilio Voice AI Hackathon, Track 1): Twilio ConversationRelay.
  POST /voice/incoming       -> TwiML <Connect><ConversationRelay url=wss://.../ws>
  WS   /ws                   -> ConversationRelay JSON protocol (setup/prompt/
                                dtmf/interrupt in, text/language/end out)
  POST /voice/connect-action -> <Connect> action callback (human handoff Dial)

Fallbacks / local demo (same brain):
  POST /voice/gather/incoming, /voice/gather/respond -> TwiML <Gather> speech
  POST /simulate             -> JSON simulator, no Twilio needed
  GET  /                     -> batik/wayang demo page
  GET  /health, /calls/{id}  -> health + per-call summary

Works fully offline with the rule-based brain; an OpenAI-compatible LLM is
used for open-ended utterances only when LLM_API_KEY is configured.

Run:  uvicorn main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from aksara import __version__
from aksara.agent import BusinessConfig, Receptionist
from aksara.llm import LLMClient
from aksara.relay import RelayHandler
from aksara.twiml import (
    DEFAULT_VOICE_EN,
    DEFAULT_VOICE_ID,
    conversation_relay_reply,
    dial_reply,
    gather_reply,
    hangup_reply,
)

BASE_DIR = Path(__file__).resolve().parent


class SimulateRequest(BaseModel):
    call_sid: str | None = None
    message: str | None = None  # omit/empty on first call to get greeting


def build_config() -> BusinessConfig:
    return BusinessConfig(
        name=os.environ.get("BUSINESS_NAME", "Warung Aksara"),
        hours_id=os.environ.get(
            "BUSINESS_HOURS_ID", "setiap hari pukul 08.00–22.00 WIB"),
        hours_en=os.environ.get(
            "BUSINESS_HOURS_EN",
            "every day from 8:00 AM to 10:00 PM Western Indonesia Time"),
        escalation_number=os.environ.get("ESCALATION_NUMBER", "").strip(),
    )


def public_urls(request: Request) -> tuple[str, str]:
    """(wss_url, connect_action_url) from PUBLIC_BASE_URL or request host."""
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if base:
        host = urlparse(base).netloc
        return f"wss://{host}/ws", f"{base}/voice/connect-action"
    host = request.headers.get("host", "localhost:8000")
    return f"wss://{host}/ws", f"https://{host}/voice/connect-action"


def create_app(receptionist: Receptionist | None = None) -> FastAPI:
    if receptionist is None:
        config = build_config()
        receptionist = Receptionist(config=config, llm=LLMClient.from_env(config.name))

    app = FastAPI(title="Aksara Voice", version=__version__)
    app.state.receptionist = receptionist
    transcription_multi = (
        os.environ.get("CR_TRANSCRIPTION_LANGUAGE", "").strip() == "multi")

    def twiml(xml: str) -> Response:
        return Response(content=xml, media_type="application/xml")

    async def verify_twilio_signature(request: Request, form) -> bool:
        """Optional X-Twilio-Signature check (TWILIO_VALIDATE_SIGNATURE=true)."""
        if os.environ.get("TWILIO_VALIDATE_SIGNATURE", "").lower() != "true":
            return True
        token = os.environ.get("TWILIO_AUTH_TOKEN", "")
        signature = request.headers.get("X-Twilio-Signature", "")
        if not token or not signature:
            return False
        url = str(request.url)
        data = url + "".join(k + form[k] for k in sorted(form.keys()))
        digest = hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()
        expected = base64.b64encode(digest).decode()
        return hmac.compare_digest(expected, signature)

    # -- demo + health -------------------------------------------------------
    @app.get("/", include_in_schema=False)
    def demo():
        return FileResponse(BASE_DIR / "static" / "index.html")

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "service": "aksara-voice",
            "version": __version__,
            "primary_path": "twilio-conversation-relay",
            "llm_enabled": receptionist.llm is not None,
            "business": receptionist.config.name,
        }

    # -- PRIMARY: ConversationRelay ------------------------------------------
    @app.post("/voice/incoming")
    async def voice_incoming(request: Request):
        form = await request.form()
        if not await verify_twilio_signature(request, form):
            return JSONResponse({"error": "invalid signature"}, status_code=403)
        # Pre-create the session so memory is keyed by CallSid from the start.
        receptionist.store.get_or_create(form.get("CallSid"))
        ws_url, action_url = public_urls(request)
        ws_url = os.environ.get("CONVERSATION_RELAY_WS_URL", "").strip() or ws_url
        return twiml(conversation_relay_reply(
            ws_url=ws_url,
            welcome_greeting=receptionist.welcome_greeting(),
            action_url=action_url,
            voice_id=os.environ.get("CR_VOICE_ID", DEFAULT_VOICE_ID),
            voice_en=os.environ.get("CR_VOICE_EN", DEFAULT_VOICE_EN),
            tts_provider=os.environ.get("CR_TTS_PROVIDER", "ElevenLabs"),
            transcription_provider=os.environ.get(
                "CR_TRANSCRIPTION_PROVIDER", "Deepgram"),
            speech_model=os.environ.get("CR_SPEECH_MODEL", "nova-3-general"),
            transcription_language=os.environ.get(
                "CR_TRANSCRIPTION_LANGUAGE", "").strip(),
        ))

    @app.websocket("/ws")
    async def relay_ws(websocket: WebSocket):
        handler = RelayHandler(receptionist,
                               transcription_multi=transcription_multi)
        await handler.handle(websocket)

    @app.post("/voice/connect-action")
    async def connect_action(request: Request):
        """<Connect> action callback after the ConversationRelay session ends.

        Human handoff: the WebSocket handler sent {"type":"end",
        "handoffData": "..."}; Twilio POSTs it back here as HandoffData.
        Dial the human when configured; on session failure, fall back to
        the Gather flow so the caller is never dropped silently.
        """
        form = await request.form()
        if not await verify_twilio_signature(request, form):
            return JSONResponse({"error": "invalid signature"}, status_code=403)
        session = receptionist.store.get_or_create(form.get("CallSid"))
        lang = session.language
        handoff = {}
        try:
            handoff = json.loads(form.get("HandoffData") or "{}")
        except ValueError:
            handoff = {}

        if handoff.get("reasonCode") == "live-agent-handoff":
            if receptionist.config.escalation_number:
                msg = ("Menghubungkan ke tim kami." if lang == "id"
                       else "Connecting you to our team.")
                return twiml(dial_reply(msg, lang,
                                        receptionist.config.escalation_number))
            msg = ("Permintaan Anda sudah dicatat. Tim kami akan menghubungi "
                   "kembali. Terima kasih." if lang == "id" else
                   "Your request is noted. Our team will call you back. Thank you.")
            return twiml(hangup_reply(msg, lang))

        if (form.get("SessionStatus") or "").lower() == "failed":
            result = receptionist.greet(session)
            return twiml(gather_reply(result["reply"], result["language"]))

        return twiml('<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>')

    # -- FALLBACK: TwiML <Gather> speech (local demo / no ConversationRelay) --
    @app.post("/voice/gather/incoming")
    async def gather_incoming(request: Request):
        form = await request.form()
        if not await verify_twilio_signature(request, form):
            return JSONResponse({"error": "invalid signature"}, status_code=403)
        session = receptionist.store.get_or_create(form.get("CallSid"))
        result = receptionist.greet(session)
        return twiml(gather_reply(result["reply"], result["language"]))

    @app.post("/voice/gather/respond")
    async def gather_respond(request: Request):
        form = await request.form()
        if not await verify_twilio_signature(request, form):
            return JSONResponse({"error": "invalid signature"}, status_code=403)
        session = receptionist.store.get_or_create(form.get("CallSid"))
        speech = (form.get("SpeechResult") or "").strip()
        result = receptionist.handle(session, speech)
        if result["escalated"] and receptionist.config.escalation_number:
            return twiml(dial_reply(
                result["reply"], result["language"],
                receptionist.config.escalation_number))
        if result["done"]:
            return twiml(hangup_reply(result["reply"], result["language"]))
        return twiml(gather_reply(result["reply"], result["language"]))

    @app.post("/voice/status")
    async def voice_status(request: Request):
        """Twilio status callback: mark the call ended, return its summary."""
        form = await request.form()
        session = receptionist.store.get(form.get("CallSid") or "")
        if session is None:
            return JSONResponse({"error": "unknown call"}, status_code=404)
        if (form.get("CallStatus") or "").lower() in ("completed", "failed",
                                                      "busy", "no-answer"):
            session.done = True
        return session.summary(receptionist.config)

    # -- JSON simulator (no Twilio needed) -----------------------------------
    @app.post("/simulate")
    def simulate(payload: SimulateRequest):
        session = receptionist.store.get_or_create(payload.call_sid)
        if not payload.message:
            return receptionist.greet(session)
        return receptionist.handle(session, payload.message)

    @app.get("/calls/{call_sid}")
    def call_summary(call_sid: str):
        session = receptionist.store.get(call_sid)
        if session is None:
            return JSONResponse({"error": "unknown call"}, status_code=404)
        return session.summary(receptionist.config)

    @app.post("/calls/{call_sid}/reset")
    def call_reset(call_sid: str):
        return {"reset": receptionist.store.reset(call_sid), "call_sid": call_sid}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
