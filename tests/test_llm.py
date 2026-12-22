"""Optional LLM: used only for open-ended utterances; any failure falls
back to the rule-based reply. Mocked transport — no network, no real key."""

import httpx

from aksara.agent import BusinessConfig, Receptionist
from aksara.llm import LLMClient


def _client(handler):
    return LLMClient(api_key="test-key", base_url="https://llm.example/v1",
                     model="test-model",
                     transport=httpx.MockTransport(handler))


def test_llm_answers_unknown_intent():
    def handler(request):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "Ada wifi gratis, silakan mampir!"}}]})

    r = Receptionist(config=BusinessConfig(), llm=_client(handler))
    s = r.store.get_or_create("CA-llm-1")
    out = r.handle(s, "Apakah ada wifi?")
    assert out["intent"] == "llm"
    assert "wifi" in out["reply"]


def test_llm_failure_falls_back_to_rules():
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    r = Receptionist(config=BusinessConfig(), llm=_client(handler))
    s = r.store.get_or_create("CA-llm-2")
    out = r.handle(s, "Apakah ada wifi?")
    assert out["intent"] == "unknown"
    assert "jam buka" in out["reply"].lower()


def test_known_intents_never_call_llm():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "should not be used"}}]})

    r = Receptionist(config=BusinessConfig(), llm=_client(handler))
    s = r.store.get_or_create("CA-llm-3")
    out = r.handle(s, "Jam buka berapa?")
    assert out["intent"] == "hours"
    assert calls == []
