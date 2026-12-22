"""Brain tests: bilingual intents, reservation flow, escalation, summary.
Fully offline — no API keys, no network."""

from aksara.agent import classify_intent, detect_language, parse_party_size


def test_detect_language():
    assert detect_language("Jam buka berapa?") == "id"
    assert detect_language("What are your opening hours?") == "en"
    assert detect_language("ok", previous="en") == "en"  # tie keeps previous


def test_classify_intent_bilingual():
    assert classify_intent("Jam buka berapa?") == "hours"
    assert classify_intent("What time do you open?") == "hours"
    assert classify_intent("Harga menunya berapa?") == "pricing"
    assert classify_intent("How much is the family package?") == "pricing"
    assert classify_intent("Saya mau reservasi meja") == "reservation"
    assert classify_intent("I want to book a table") == "reservation"
    assert classify_intent("Saya mau bicara dengan manusia") == "human"
    assert classify_intent("Can I talk to a human?") == "human"
    assert classify_intent("cuaca hari ini gimana") == "unknown"


def test_parse_party_size():
    assert parse_party_size("4 orang") == 4
    assert parse_party_size("empat orang") == 4
    assert parse_party_size("for six people") == 6
    assert parse_party_size("nanti saja") is None


def test_hours_and_pricing_id(receptionist):
    s = receptionist.store.get_or_create("CA-test-1")
    r = receptionist.handle(s, "Jam buka berapa?")
    assert r["intent"] == "hours" and r["language"] == "id"
    assert "08.00" in r["reply"]
    r = receptionist.handle(s, "Harga menunya berapa?")
    assert r["intent"] == "pricing" and "Rp25.000" in r["reply"]


def test_hours_and_pricing_en(receptionist):
    s = receptionist.store.get_or_create("CA-test-2")
    r = receptionist.handle(s, "What are your opening hours?")
    assert r["intent"] == "hours" and r["language"] == "en"
    assert "8:00 AM" in r["reply"]
    r = receptionist.handle(s, "How much is the family package?")
    assert r["intent"] == "pricing" and "Rp120.000" in r["reply"]


def test_reservation_flow_id(receptionist):
    s = receptionist.store.get_or_create("CA-test-3")
    r = receptionist.handle(s, "Saya mau reservasi meja")
    assert "nama" in r["reply"].lower()
    r = receptionist.handle(s, "Nama saya Budi")
    assert "kapan" in r["reply"].lower()
    r = receptionist.handle(s, "Besok jam tujuh malam")
    assert "berapa orang" in r["reply"].lower()
    r = receptionist.handle(s, "Empat orang")
    assert r["reservation"]["complete"] is True
    assert r["reservation"]["name"] == "Budi"
    assert r["reservation"]["party_size"] == 4
    assert "Budi" in r["summary"]["summary_text"]


def test_reservation_flow_en_with_reprompt(receptionist):
    s = receptionist.store.get_or_create("CA-test-4")
    receptionist.handle(s, "I want to book a table")
    receptionist.handle(s, "My name is Sarah")
    receptionist.handle(s, "Tomorrow at seven in the evening")
    r = receptionist.handle(s, "a lot of people")  # unclear -> reprompt
    assert "1 and 50" in r["reply"]
    r = receptionist.handle(s, "six people")
    assert r["reservation"]["complete"] is True
    assert r["reservation"]["party_size"] == 6
    assert "Sarah" in r["summary"]["summary_text"]


def test_human_escalation_interrupts_reservation(receptionist):
    s = receptionist.store.get_or_create("CA-test-5")
    receptionist.handle(s, "Saya mau reservasi meja")
    r = receptionist.handle(s, "Sudah, saya mau bicara dengan manusia saja")
    assert r["escalated"] is True and r["done"] is True


def test_unknown_gets_menu_not_hallucination(receptionist):
    s = receptionist.store.get_or_create("CA-test-6")
    r = receptionist.handle(s, "Apakah ada wifi dan parkir motor?")
    assert r["intent"] == "unknown"
    assert "jam buka" in r["reply"].lower()


def test_memory_is_per_call_sid(receptionist):
    a = receptionist.store.get_or_create("CA-a")
    b = receptionist.store.get_or_create("CA-b")
    receptionist.handle(a, "Saya mau reservasi meja")
    r = receptionist.handle(b, "Jam buka berapa?")
    assert r["intent"] == "hours"
    assert b.reservation_step == ""
    assert a.reservation_step == "name"


def test_greeting_and_goodbye(receptionist):
    s = receptionist.store.get_or_create("CA-test-7")
    r = receptionist.greet(s)
    assert "Warung Aksara" in r["reply"]
    r = receptionist.handle(s, "Cukup, terima kasih, dadah")
    assert r["done"] is True
