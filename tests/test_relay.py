"""ConversationRelay WebSocket protocol tests.

Inbound payloads follow Twilio's official WebSocket-messages examples
(setup / prompt / dtmf / interrupt); outbound assertions check the
documented text-token, language-switch, and end/handoffData formats.
Offline: TestClient WebSocket, no Twilio, no keys.
"""

import json


def _collect_until_last(ws):
    """Read text tokens until the final empty last=true token."""
    tokens, others = [], []
    while True:
        msg = ws.receive_json()
        if msg["type"] == "text":
            tokens.append(msg)
            if msg["last"]:
                return tokens, others
        else:
            others.append(msg)


def test_relay_setup_prompt_hours_id(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({
            "type": "setup", "sessionId": "VX00000000000000000000000000000000",
            "accountSid": "ACXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
            "callSid": "CA-relay-ws-1", "from": "+18005550100",
            "to": "+18005550101", "direction": "inbound",
            "callStatus": "RINGING", "customParameters": {},
        })
        ws.send_json({"type": "prompt", "voicePrompt": "Jam buka berapa?",
                      "lang": "id-ID", "last": True})
        tokens, others = _collect_until_last(ws)
    spoken = "".join(t["token"] for t in tokens)
    assert "08.00" in spoken
    assert tokens[0]["lang"] == "id-ID"
    assert tokens[-1]["token"] == "" and tokens[-1]["last"] is True
    assert others == []  # no language switch needed


def test_relay_english_prompt_switches_language(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-relay-ws-2",
                      "customParameters": {}})
        ws.send_json({"type": "prompt",
                      "voicePrompt": "What are your opening hours?",
                      "lang": "en-US", "last": True})
        first = ws.receive_json()
        assert first == {"type": "language", "ttsLanguage": "en-US",
                         "transcriptionLanguage": "en-US"}
        tokens, _ = _collect_until_last(ws)
    assert "8:00 AM" in "".join(t["token"] for t in tokens)
    assert tokens[0]["lang"] == "en-US"


def test_relay_partial_prompt_is_ignored(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-relay-ws-3",
                      "customParameters": {}})
        ws.send_json({"type": "prompt", "voicePrompt": "Jam bu",
                      "lang": "id-ID", "last": False})
        ws.send_json({"type": "prompt", "voicePrompt": "Harga menunya berapa?",
                      "lang": "id-ID", "last": True})
        tokens, _ = _collect_until_last(ws)
    assert "Rp25.000" in "".join(t["token"] for t in tokens)


def test_relay_dtmf_menu_and_interrupt(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-relay-ws-4",
                      "customParameters": {}})
        ws.send_json({"type": "interrupt",
                      "utteranceUntilInterrupt": "Halo, selamat datang di",
                      "durationUntilInterruptMs": 460})
        ws.send_json({"type": "dtmf", "digit": "2"})  # prices
        tokens, _ = _collect_until_last(ws)
        assert "Rp" in "".join(t["token"] for t in tokens)
        ws.send_json({"type": "dtmf", "digit": "9"})  # unknown -> menu
        tokens, _ = _collect_until_last(ws)
        assert "Tekan 1" in "".join(t["token"] for t in tokens)


def test_relay_reservation_then_human_handoff_end(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-relay-ws-5",
                      "customParameters": {}})
        for utterance in ["Saya mau reservasi meja", "Budi",
                          "Besok jam tujuh malam", "4"]:
            ws.send_json({"type": "prompt", "voicePrompt": utterance,
                          "lang": "id-ID", "last": True})
            tokens, _ = _collect_until_last(ws)
        assert "Reservasi tercatat" in "".join(t["token"] for t in tokens)

        ws.send_json({"type": "prompt",
                      "voicePrompt": "Saya mau bicara dengan manusia",
                      "lang": "id-ID", "last": True})
        tokens, others = _collect_until_last(ws)
        end = ws.receive_json()
    assert end["type"] == "end"
    handoff = json.loads(end["handoffData"])
    assert handoff["reasonCode"] == "live-agent-handoff"


def test_relay_summary_recorded_per_callsid(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-relay-ws-6",
                      "customParameters": {}})
        ws.send_json({"type": "prompt", "voicePrompt": "Jam buka berapa?",
                      "lang": "id-ID", "last": True})
        _collect_until_last(ws)
    r = client.get("/calls/CA-relay-ws-6")
    assert r.status_code == 200
    assert "hours" in r.json()["intents"]
