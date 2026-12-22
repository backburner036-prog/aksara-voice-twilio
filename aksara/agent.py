"""Rule-based bilingual (Indonesian/English) receptionist brain for Aksara Voice.

Deterministic core: known intents (hours, prices, reservation, human
escalation) are always answered by rules so the agent works fully offline.
An optional LLM (see llm.py) only handles open-ended utterances, and any
LLM failure falls back to the rule-based menu reply.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Business configuration (overridable via environment, see main.py)
# --------------------------------------------------------------------------

DEFAULT_SERVICES = [
    {"id": "Nasi campur Aksara", "en": "Aksara mixed rice", "price": "Rp25.000"},
    {"id": "Ayam bakar madu", "en": "Honey grilled chicken", "price": "Rp32.000"},
    {"id": "Kopi tubruk", "en": "Tubruk coffee", "price": "Rp15.000"},
    {"id": "Paket keluarga (4 orang)", "en": "Family package (4 people)", "price": "Rp120.000"},
]


@dataclass
class BusinessConfig:
    name: str = "Warung Aksara"
    hours_id: str = "setiap hari pukul 08.00–22.00 WIB"
    hours_en: str = "every day from 8:00 AM to 10:00 PM Western Indonesia Time"
    services: list = field(default_factory=lambda: list(DEFAULT_SERVICES))
    escalation_number: str = ""  # E.164 number of a human; empty = callback note


# --------------------------------------------------------------------------
# Language + intent detection
# --------------------------------------------------------------------------

_ID_WORDS = {
    "jam", "buka", "tutup", "harga", "berapa", "reservasi", "pesan", "meja",
    "terima", "kasih", "halo", "hai", "selamat", "mau", "untuk", "orang",
    "besok", "hari", "ini", "manusia", "bicara", "tolong", "menu", "layanan",
    "kapan", "apakah", "dengan", "saya", "nama", "cukup", "dadah", "selesai",
    "pagi", "siang", "sore", "malam", "atas", "nanti", "dulu", "ya", "dong",
}
_EN_WORDS = {
    "what", "when", "hours", "open", "close", "price", "prices", "cost",
    "book", "booking", "reservation", "reserve", "table", "thank", "thanks",
    "hello", "hi", "please", "people", "tomorrow", "today", "human", "agent",
    "speak", "talk", "menu", "services", "much", "the", "you", "your", "for",
    "goodbye", "bye", "morning", "afternoon", "evening", "name", "is", "my",
}

_NUMBER_WORDS = {
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6,
    "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def detect_language(text: str, previous: str = "id") -> str:
    """Return 'id' or 'en'. Ties keep the call's previous language."""
    toks = _tokens(text)
    id_score = sum(1 for t in toks if t in _ID_WORDS)
    en_score = sum(1 for t in toks if t in _EN_WORDS)
    if id_score > en_score:
        return "id"
    if en_score > id_score:
        return "en"
    return previous if previous in ("id", "en") else "id"


def _has(text: str, *phrases: str) -> bool:
    low = " " + " ".join(_tokens(text)) + " "
    return any((" " + p + " ") in low or p in text.lower() for p in phrases)


def classify_intent(text: str) -> str:
    """Map an utterance to an intent. Order matters: escalation wins."""
    t = text.lower()
    if _has(t, "manusia", "operator", "admin", "customer service", "cs",
            "human", "real person", "representative", "bicara dengan orang",
            "talk to someone", "speak to someone", "agent"):
        return "human"
    if _has(t, "reservasi", "booking", "pesan meja", "book a table",
            "reserve", "reservation", "book"):
        return "reservation"
    if _has(t, "jam buka", "buka jam", "kapan buka", "jam operasional",
            "opening hours", "when do you open", "what time", "hours",
            "buka", "tutup", "open", "close"):
        return "hours"
    if _has(t, "harga", "berapa", "menu", "layanan", "price", "prices",
            "cost", "how much", "services", "service"):
        return "pricing"
    if _has(t, "dadah", "selamat tinggal", "cukup", "selesai", "goodbye",
            "bye", "that is all", "that's all"):
        return "goodbye"
    if _has(t, "terima kasih", "makasih", "thank"):
        return "thanks"
    if _has(t, "halo", "hai", "selamat pagi", "selamat siang",
            "selamat sore", "selamat malam", "hello", "hi",
            "good morning", "good afternoon", "good evening"):
        return "greeting"
    return "unknown"


def parse_party_size(text: str) -> int | None:
    m = re.search(r"\d+", text)
    if m:
        return int(m.group())
    for tok in _tokens(text):
        if tok in _NUMBER_WORDS:
            return _NUMBER_WORDS[tok]
    return None


# --------------------------------------------------------------------------
# Per-call memory
# --------------------------------------------------------------------------

@dataclass
class CallSession:
    call_sid: str
    language: str = "id"
    turns: list = field(default_factory=list)       # [{role, text, intent?}]
    intents: list = field(default_factory=list)
    reservation: dict = field(default_factory=dict)
    reservation_step: str = ""                      # '', name, when, party
    escalated: bool = False
    done: bool = False
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None

    def summary(self, config: BusinessConfig) -> dict:
        res = self.reservation or None
        if self.language == "en":
            bits = [f"Call {self.call_sid} at {config.name}."]
            if self.intents:
                bits.append("Topics: " + ", ".join(self.intents) + ".")
            if res and res.get("complete"):
                bits.append(
                    f"Reservation for {res.get('name')}, {res.get('party_size')} "
                    f"people, {res.get('when')}."
                )
            if self.escalated:
                bits.append("Escalated to a human.")
        else:
            bits = [f"Panggilan {self.call_sid} di {config.name}."]
            if self.intents:
                bits.append("Topik: " + ", ".join(self.intents) + ".")
            if res and res.get("complete"):
                bits.append(
                    f"Reservasi atas nama {res.get('name')}, "
                    f"{res.get('party_size')} orang, {res.get('when')}."
                )
            if self.escalated:
                bits.append("Diteruskan ke manusia.")
        return {
            "call_sid": self.call_sid,
            "language": self.language,
            "turn_count": len(self.turns),
            "intents": list(self.intents),
            "reservation": res,
            "escalated": self.escalated,
            "done": self.done,
            "summary_text": " ".join(bits),
        }


class SessionStore:
    """In-memory per-CallSid store (swap for Redis in production)."""

    def __init__(self, max_sessions: int = 1000):
        self._sessions: dict[str, CallSession] = {}
        self._lock = threading.Lock()
        self._max = max_sessions

    def get_or_create(self, call_sid: str | None) -> CallSession:
        sid = call_sid or f"SIM-{uuid.uuid4().hex[:12]}"
        with self._lock:
            if sid not in self._sessions:
                if len(self._sessions) >= self._max:
                    oldest = min(self._sessions.values(), key=lambda s: s.started_at)
                    del self._sessions[oldest.call_sid]
                self._sessions[sid] = CallSession(call_sid=sid)
            return self._sessions[sid]

    def get(self, call_sid: str) -> CallSession | None:
        with self._lock:
            return self._sessions.get(call_sid)

    def reset(self, call_sid: str) -> bool:
        with self._lock:
            return self._sessions.pop(call_sid, None) is not None


# --------------------------------------------------------------------------
# Replies
# --------------------------------------------------------------------------

def _t(lang: str, id_text: str, en_text: str) -> str:
    return en_text if lang == "en" else id_text


class Receptionist:
    def __init__(self, config: BusinessConfig | None = None, llm=None):
        self.config = config or BusinessConfig()
        self.llm = llm  # optional object with .reply(history, lang) -> str|None
        self.store = SessionStore()

    # -- greeting ----------------------------------------------------------
    def welcome_greeting(self) -> str:
        """Spoken by ConversationRelay itself (welcomeGreeting attribute)."""
        return (
            f"Halo, selamat datang di {self.config.name}. Saya Aksara, "
            "resepsionis virtual. Tanya jam buka, harga, atau reservasi — "
            "atau tekan 1, 2, 3. Tekan 0 untuk bicara dengan manusia. "
            "You can also speak English."
        )

    def greet(self, session: CallSession) -> dict:
        name = self.config.name
        reply = (
            f"Halo, selamat datang di {name}. Saya Aksara, resepsionis virtual. "
            "Saya bisa membantu info jam buka, harga dan layanan, reservasi, "
            "atau menghubungkan ke manusia. Ada yang bisa saya bantu? "
            f"Hello, welcome to {name}. You can also speak English."
        )
        session.turns.append({"role": "assistant", "text": reply, "intent": "greeting"})
        if "greeting" not in session.intents:
            session.intents.append("greeting")
        return self._result(session, reply, "greeting")

    # -- main turn ---------------------------------------------------------
    def handle(self, session: CallSession, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            reply = _t(session.language,
                       "Maaf, saya tidak mendengar apa-apa. Silakan ulangi.",
                       "Sorry, I did not hear anything. Please say that again.")
            return self._result(session, reply, "silence")

        session.language = detect_language(text, session.language)
        lang = session.language
        session.turns.append({"role": "caller", "text": text})

        # Mid-reservation answers are consumed by the flow first, unless the
        # caller clearly asks for a human.
        if session.reservation_step and classify_intent(text) != "human":
            return self._reservation_step(session, text)

        intent = classify_intent(text)
        if intent not in session.intents:
            session.intents.append(intent)
        cfg = self.config

        if intent == "human":
            session.escalated = True
            session.done = True
            session.ended_at = time.time()
            if cfg.escalation_number:
                reply = _t(lang,
                           "Baik, saya hubungkan ke tim kami sekarang. Mohon tunggu sebentar.",
                           "Of course, connecting you to our team now. Please hold.")
            else:
                reply = _t(lang,
                           "Baik, permintaan bicara dengan manusia sudah saya catat. "
                           "Tim kami akan menghubungi kembali secepatnya. Terima kasih.",
                           "Of course, I have noted your request to speak with a human. "
                           "Our team will call you back as soon as possible. Thank you.")
            return self._result(session, reply, intent)

        if intent == "reservation":
            session.reservation = {}
            session.reservation_step = "name"
            reply = _t(lang,
                       "Siap, saya bantu reservasi. Atas nama siapa reservasinya?",
                       "Sure, I can help with a reservation. What name should I put it under?")
            return self._result(session, reply, intent)

        if intent == "hours":
            reply = _t(lang,
                       f"Kami buka {cfg.hours_id}. Ada lagi yang bisa saya bantu?",
                       f"We are open {cfg.hours_en}. Anything else I can help with?")
            return self._result(session, reply, intent)

        if intent == "pricing":
            items = "; ".join(
                f"{s['en'] if lang == 'en' else s['id']} {s['price']}"
                for s in cfg.services
            )
            reply = _t(lang,
                       f"Berikut daftar harga kami: {items}. Mau reservasi sekalian?",
                       f"Here are our prices: {items}. Would you like to book a table?")
            return self._result(session, reply, intent)

        if intent == "goodbye":
            session.done = True
            session.ended_at = time.time()
            reply = _t(lang,
                       f"Terima kasih sudah menghubungi {cfg.name}. Sampai jumpa!",
                       f"Thank you for calling {cfg.name}. Goodbye!")
            return self._result(session, reply, intent)

        if intent == "thanks":
            reply = _t(lang,
                       "Sama-sama. Ada lagi yang bisa saya bantu?",
                       "You are welcome. Anything else I can help with?")
            return self._result(session, reply, intent)

        if intent == "greeting":
            reply = _t(lang,
                       f"Halo! Selamat datang di {cfg.name}. Mau tanya jam buka, "
                       "harga, reservasi, atau bicara dengan manusia?",
                       f"Hello! Welcome to {cfg.name}. Ask me about opening hours, "
                       "prices, reservations, or say 'human' to reach our team.")
            return self._result(session, reply, intent)

        # Unknown / open-ended: optional LLM, else rule-based menu.
        if self.llm is not None:
            llm_reply = self.llm.reply(session, text)
            if llm_reply:
                return self._result(session, llm_reply, "llm")

        reply = _t(lang,
                   "Maaf, saya belum paham. Saya bisa membantu: jam buka, harga "
                   "dan layanan, reservasi, atau bicara dengan manusia. "
                   "Silakan pilih salah satu.",
                   "Sorry, I did not quite catch that. I can help with opening "
                   "hours, prices and services, reservations, or connecting you "
                   "to a human. Please pick one.")
        return self._result(session, reply, "unknown")

    # -- reservation flow ----------------------------------------------------
    def _reservation_step(self, session: CallSession, text: str) -> dict:
        lang = session.language
        step = session.reservation_step
        if "reservation" not in session.intents:
            session.intents.append("reservation")

        if step == "name":
            name = re.sub(r"(?i)^(nama saya|atas nama|my name is|i am|i'm)\s+", "", text).strip(" .")
            session.reservation["name"] = name or text
            session.reservation_step = "when"
            reply = _t(lang,
                       f"Baik, atas nama {session.reservation['name']}. "
                       "Reservasi untuk kapan? Sebutkan hari dan jamnya.",
                       f"Thanks, {session.reservation['name']}. "
                       "When would you like the reservation? Please say the day and time.")
            return self._result(session, reply, "reservation")

        if step == "when":
            session.reservation["when"] = text
            session.reservation_step = "party"
            reply = _t(lang,
                       "Untuk berapa orang?",
                       "For how many people?")
            return self._result(session, reply, "reservation")

        if step == "party":
            size = parse_party_size(text)
            if size is None or not (1 <= size <= 50):
                reply = _t(lang,
                           "Maaf, jumlah orangnya belum jelas. Sebutkan angka 1 sampai 50, ya.",
                           "Sorry, I need a number of people between 1 and 50.")
                return self._result(session, reply, "reservation")
            session.reservation["party_size"] = size
            session.reservation["complete"] = True
            session.reservation_step = ""
            r = session.reservation
            reply = _t(lang,
                       f"Reservasi tercatat: atas nama {r['name']}, {size} orang, "
                       f"{r['when']}. Kami tunggu kedatangannya. Ada lagi yang bisa saya bantu?",
                       f"Reservation confirmed: {r['name']}, {size} people, "
                       f"{r['when']}. We look forward to seeing you. Anything else?")
            return self._result(session, reply, "reservation")

        session.reservation_step = ""
        return self.handle(session, text)

    # -- helpers -------------------------------------------------------------
    def _result(self, session: CallSession, reply: str, intent: str) -> dict:
        session.turns.append({"role": "assistant", "text": reply, "intent": intent})
        return {
            "call_sid": session.call_sid,
            "reply": reply,
            "intent": intent,
            "language": session.language,
            "escalated": session.escalated,
            "done": session.done,
            "reservation": session.reservation or None,
            "summary": session.summary(self.config),
        }
