"""Twilio ConversationRelay WebSocket protocol handler.

Message formats verified against Twilio's official documentation
(accessed 2026-12-22):
- TwiML noun: https://www.twilio.com/docs/voice/twiml/connect/conversationrelay
- WebSocket messages:
  https://www.twilio.com/docs/voice/conversationrelay/websocket-messages

Inbound (Twilio -> app):  setup, prompt, dtmf, interrupt, info, error
Outbound (app -> Twilio): text (token/last/lang), language (switch),
                          end (handoffData JSON string)

Note: an older Twilio tutorial calls the end message "end-session"; the
current WebSocket-messages reference specifies type "end", which is what
we send.
"""

from __future__ import annotations

import json
import logging
import re

log = logging.getLogger("aksara.relay")

LANG_CODE = {"id": "id-ID", "en": "en-US"}

# DTMF menu (announced in the welcome greeting): 1 hours, 2 prices,
# 3 reservation, 0 human.
_DTMF_UTTERANCE = {
    "id": {"1": "Jam buka berapa?", "2": "Harga menunya berapa?",
           "3": "Saya mau reservasi meja", "0": "Saya mau bicara dengan manusia"},
    "en": {"1": "What are your opening hours?", "2": "How much are your prices?",
           "3": "I want to book a table", "0": "I want to talk to a human"},
}


def split_tokens(reply: str) -> list[str]:
    """Split a reply into sentence-sized tokens for streaming TTS."""
    parts = re.split(r"(?<=[.!?])\s+", reply.strip())
    return [p for p in parts if p] or [reply]


class RelayHandler:
    """One instance per WebSocket connection; brain is shared."""

    def __init__(self, receptionist, transcription_multi: bool = False):
        self.receptionist = receptionist
        self.session = None
        self.active_lang = "id"          # welcome greeting is Indonesian-first
        self.transcription_multi = transcription_multi

    async def handle(self, websocket) -> None:
        await websocket.accept()
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    msg = json.loads(raw)
                except (ValueError, TypeError):
                    log.warning("relay: ignoring non-JSON message")
                    continue
                if not await self.dispatch(websocket, msg):
                    break
        except Exception:  # disconnect or transport error: end quietly
            log.info("relay: connection closed")
        finally:
            if self.session is not None:
                self.session.done = True

    async def dispatch(self, websocket, msg: dict) -> bool:
        """Handle one inbound message. Returns False to close the socket."""
        mtype = msg.get("type")

        if mtype == "setup":
            self.session = self.receptionist.store.get_or_create(msg.get("callSid"))
            self.session.turns.append({
                "role": "system",
                "text": f"ConversationRelay setup from={msg.get('from', '')} "
                        f"to={msg.get('to', '')}",
            })
            log.info("relay: setup callSid=%s", self.session.call_sid)
            return True

        if self.session is None:
            # Prompt before setup (should not happen): start an anonymous call.
            self.session = self.receptionist.store.get_or_create(None)

        if mtype == "prompt":
            if not msg.get("last", True):
                return True  # partial transcript; wait for the final turn
            text = (msg.get("voicePrompt") or "").strip()
            lang_hint = (msg.get("lang") or "").lower()
            if lang_hint.startswith("en"):
                self.session.language = "en"
            elif lang_hint.startswith("id"):
                self.session.language = "id"
            if not text:
                return True
            return await self._reply(websocket, text)

        if mtype == "dtmf":
            digit = str(msg.get("digit", ""))
            if self.session.reservation_step == "party" and digit.isdigit():
                return await self._reply(websocket, digit)
            utterance = _DTMF_UTTERANCE[self.session.language].get(digit)
            if utterance is None:
                menu = ("Tekan 1 untuk jam buka, 2 untuk harga, 3 untuk "
                        "reservasi, atau 0 untuk bicara dengan manusia."
                        if self.session.language == "id" else
                        "Press 1 for opening hours, 2 for prices, 3 for a "
                        "reservation, or 0 to talk to a human.")
                await self._send_text(websocket, menu, self.session.language)
                return True
            return await self._reply(websocket, utterance)

        if mtype == "interrupt":
            spoken = msg.get("utteranceUntilInterrupt", "")
            self.session.turns.append(
                {"role": "system", "text": f"interrupted after: {spoken}"})
            log.info("relay: interrupt after %r (%s ms)", spoken,
                     msg.get("durationUntilInterruptMs"))
            return True

        if mtype in ("info", "error"):
            log.info("relay: %s %s", mtype, msg.get("description", msg.get("name", "")))
            return True

        log.warning("relay: unknown message type %r", mtype)
        return True

    async def _reply(self, websocket, text: str) -> bool:
        result = self.receptionist.handle(self.session, text)
        lang = result["language"]

        if lang != self.active_lang:
            switch = {"type": "language", "ttsLanguage": LANG_CODE[lang]}
            if not self.transcription_multi:
                switch["transcriptionLanguage"] = LANG_CODE[lang]
            await websocket.send_json(switch)
            self.active_lang = lang

        await self._send_text(websocket, result["reply"], lang)

        if result["escalated"] or result["done"]:
            reason = ("live-agent-handoff" if result["escalated"]
                      else "caller-finished")
            await websocket.send_json({
                "type": "end",
                "handoffData": json.dumps({
                    "reasonCode": reason,
                    "reason": ("The caller wants to talk to a real person"
                               if result["escalated"] else "Conversation finished"),
                    "intent": result["intent"],
                    "language": lang,
                }),
            })
            return False
        return True

    async def _send_text(self, websocket, reply: str, lang: str) -> None:
        tokens = split_tokens(reply)
        for i, token in enumerate(tokens):
            payload = {"type": "text", "token": token, "last": False}
            if i == 0:
                payload["lang"] = LANG_CODE[lang]
            await websocket.send_json(payload)
        # Final empty token signals the end of the talk cycle.
        await websocket.send_json({"type": "text", "token": "", "last": True})
