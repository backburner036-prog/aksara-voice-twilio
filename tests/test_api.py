"""HTTP API tests: health, ConversationRelay TwiML, Gather fallback,
connect-action handoff, simulator, summary. Offline, no keys."""

import json


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["primary_path"] == "twilio-conversation-relay"
    assert body["llm_enabled"] is False  # no key in tests -> offline brain


def test_demo_page_has_batik_wayang_no_external_assets(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert "Aksara Voice" in html
    assert "gunungan" in html.lower()
    assert "http://" not in html and "https://" not in html  # no external assets


def test_incoming_returns_conversation_relay_twiml(client):
    r = client.post("/voice/incoming", data={"CallSid": "CA-relay-1"})
    assert r.status_code == 200
    xml = r.text
    assert "<Connect" in xml and "<ConversationRelay" in xml
    assert 'url="wss://testserver/ws"' in xml
    assert 'language="id-ID"' in xml
    assert "welcomeGreeting=" in xml
    assert 'dtmfDetection="true"' in xml
    assert '<Language code="en-US"' in xml
    assert 'action="https://testserver/voice/connect-action"' in xml
    assert "<Gather" not in xml  # primary path is ConversationRelay


def test_gather_fallback_flow(client):
    r = client.post("/voice/gather/incoming", data={"CallSid": "CA-gather-1"})
    assert "<Gather" in r.text and 'input="speech"' in r.text
    r = client.post("/voice/gather/respond",
                    data={"CallSid": "CA-gather-1",
                          "SpeechResult": "Jam buka berapa?"})
    assert "08.00" in r.text and "<Gather" in r.text
    r = client.post("/voice/gather/respond",
                    data={"CallSid": "CA-gather-1",
                          "SpeechResult": "Saya mau bicara dengan manusia"})
    assert "<Hangup" in r.text  # no escalation number configured in tests


def test_connect_action_handoff_without_number(client):
    client.post("/voice/incoming", data={"CallSid": "CA-handoff-1"})
    r = client.post("/voice/connect-action", data={
        "CallSid": "CA-handoff-1",
        "SessionStatus": "ended",
        "HandoffData": json.dumps({"reasonCode": "live-agent-handoff"}),
    })
    assert r.status_code == 200
    assert "<Hangup" in r.text and "dicatat" in r.text


def test_connect_action_failed_session_falls_back_to_gather(client):
    r = client.post("/voice/connect-action", data={
        "CallSid": "CA-failed-1", "SessionStatus": "failed",
        "ErrorCode": "64102",
    })
    assert "<Gather" in r.text


def test_simulate_full_reservation_and_summary(client):
    sid = "SIM-test-1"
    r = client.post("/simulate", json={"call_sid": sid})
    assert "Warung Aksara" in r.json()["reply"]
    for msg in ["Saya mau reservasi meja", "Budi",
                "Besok jam tujuh malam", "4 orang"]:
        r = client.post("/simulate", json={"call_sid": sid, "message": msg})
    body = r.json()
    assert body["reservation"]["complete"] is True
    r = client.get(f"/calls/{sid}")
    assert r.status_code == 200
    assert "Budi" in r.json()["summary_text"]
    r = client.post(f"/calls/{sid}/reset")
    assert r.json()["reset"] is True
    assert client.get(f"/calls/{sid}").status_code == 404


def test_status_callback_returns_summary(client):
    client.post("/simulate", json={"call_sid": "CA-status-1",
                                   "message": "Jam buka berapa?"})
    r = client.post("/voice/status", data={"CallSid": "CA-status-1",
                                           "CallStatus": "completed"})
    assert r.status_code == 200
    assert r.json()["done"] is True
    assert "hours" in r.json()["intents"]
