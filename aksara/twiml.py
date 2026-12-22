"""Minimal TwiML builder (no Twilio SDK dependency).

Only the verbs Aksara Voice needs: Say, Gather (speech), Dial, Hangup.
All dynamic text is XML-escaped.
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

HINTS = (
    "jam buka,harga,reservasi,pesan meja,manusia,operator,terima kasih,"
    "opening hours,price,reservation,book a table,human,thank you"
)


def _say(text: str, language: str) -> str:
    lang = "en-US" if language == "en" else "id-ID"
    return f"<Say language={quoteattr(lang)}>{escape(text)}</Say>"


# Default ElevenLabs voices per Twilio's ConversationRelay voice docs
# (id-ID and en-US rows of the default-voice-settings table).
DEFAULT_VOICE_ID = "1k39YpzqXZn52BgyLyGO"
DEFAULT_VOICE_EN = "UgBBYS2sOqTuMpoF3BR0"


def conversation_relay_reply(
    ws_url: str,
    welcome_greeting: str,
    action_url: str,
    voice_id: str = DEFAULT_VOICE_ID,
    voice_en: str = DEFAULT_VOICE_EN,
    tts_provider: str = "ElevenLabs",
    transcription_provider: str = "Deepgram",
    speech_model: str = "nova-3-general",
    transcription_language: str = "",
) -> str:
    """Primary hackathon path: <Connect><ConversationRelay .../></Connect>.

    Indonesian-first (language=id-ID) with an en-US <Language> child so the
    WebSocket handler can switch languages mid-call. When
    transcription_language="multi", Twilio auto-detects the caller's
    language (requires Deepgram STT + ElevenLabs TTS per Twilio docs).
    """
    attrs = [
        f"url={quoteattr(ws_url)}",
        f"welcomeGreeting={quoteattr(welcome_greeting)}",
        'dtmfDetection="true"',
        'interruptible="any"',
        f"hints={quoteattr(HINTS)}",
    ]
    if transcription_language == "multi":
        attrs += [
            'ttsLanguage="id-ID"',
            'transcriptionLanguage="multi"',
        ]
    else:
        attrs.append('language="id-ID"')
    attrs += [
        f"ttsProvider={quoteattr(tts_provider)}",
        f"voice={quoteattr(voice_id)}",
        f"transcriptionProvider={quoteattr(transcription_provider)}",
        f"speechModel={quoteattr(speech_model)}",
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Connect action={quoteattr(action_url)}>"
        f"<ConversationRelay {' '.join(attrs)}>"
        f'<Language code="id-ID" ttsProvider={quoteattr(tts_provider)} '
        f"voice={quoteattr(voice_id)} "
        f"transcriptionProvider={quoteattr(transcription_provider)} "
        f"speechModel={quoteattr(speech_model)}/>"
        f'<Language code="en-US" ttsProvider={quoteattr(tts_provider)} '
        f"voice={quoteattr(voice_en)} "
        f"transcriptionProvider={quoteattr(transcription_provider)} "
        f"speechModel={quoteattr(speech_model)}/>"
        "</ConversationRelay>"
        "</Connect>"
        "</Response>"
    )


def gather_reply(reply: str, language: str, action: str = "/voice/gather/respond") -> str:
    """Speak `reply`, then listen for the caller's next utterance."""
    speech_lang = "en-US" if language == "en" else "id-ID"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather input="speech" action={quoteattr(action)} method="POST" '
        f'language={quoteattr(speech_lang)} speechTimeout="auto" '
        f'actionOnEmptyResult="true" hints={quoteattr(HINTS)}>'
        f"{_say(reply, language)}"
        "</Gather>"
        "</Response>"
    )


def dial_reply(reply: str, language: str, number: str) -> str:
    """Speak `reply`, then dial a human."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"{_say(reply, language)}"
        f"<Dial>{escape(number)}</Dial>"
        "</Response>"
    )


def hangup_reply(reply: str, language: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"{_say(reply, language)}"
        "<Hangup/>"
        "</Response>"
    )
