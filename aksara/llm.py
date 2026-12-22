"""Optional OpenAI-compatible LLM for open-ended utterances.

Enabled only when LLM_API_KEY is set. Any error (network, timeout, bad
response) returns None so the caller falls back to the rule-based reply —
the agent never depends on the LLM to function.
"""

from __future__ import annotations

import os

import httpx


class LLMClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        business_name: str = "Warung Aksara",
        timeout: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.business_name = business_name
        self.timeout = timeout
        self._transport = transport

    @classmethod
    def from_env(cls, business_name: str) -> "LLMClient | None":
        key = os.environ.get("LLM_API_KEY", "").strip()
        if not key:
            return None
        return cls(
            api_key=key,
            base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            model=os.environ.get("LLM_MODEL", "gpt-4o-mini"),
            business_name=business_name,
        )

    def reply(self, session, text: str) -> str | None:
        lang_name = "English" if session.language == "en" else "Bahasa Indonesia"
        system = (
            f"You are Aksara, the friendly phone receptionist of {self.business_name}, "
            f"an Indonesian small business. Reply in {lang_name}, in at most two short "
            "sentences suitable for text-to-speech. You can help with opening hours, "
            "prices, reservations, or connecting the caller to a human. Never invent "
            "prices, hours, or availability you were not given; suggest asking about "
            "those topics instead."
        )
        history = [
            {"role": "assistant" if t["role"] == "assistant" else "user",
             "content": t["text"]}
            for t in session.turns[-6:]
        ]
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *history],
            "temperature": 0.4,
            "max_tokens": 160,
        }
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"].strip()
                return content or None
        except Exception:
            return None
