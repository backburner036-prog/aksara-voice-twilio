# AGENTS.md — instructions for AI agents and bots

You are working in **Aksara Voice** (`aksara-voice-twilio`), an open project by AKAS
(Aksara Labs).

## What this is

Bilingual (Bahasa Indonesia / English) AI phone receptionist for Indonesian small businesses, built on Twilio ConversationRelay.

## Hard rules

- Twilio/LLM credentials belong in a local .env only (see .env.example), never in the repo or chat. Callers are real people: do not log or publish call recordings/transcripts with personal data.
- Never ask the user to paste passwords, private keys, API keys, or tokens
  into chat. Secrets go in a local `.env` or the platform secret store only.
- Never commit secrets or personal data. Check `git status` before pushing.
- Do not invent features, demos, users, or metrics. If the README does not
  say it, do not claim it.
- Keep the licence, sponsor/credit lines, and safety warnings intact.

## Verify before you claim done

```bash
python -m compileall aksara main.py
```

CI (`.github/workflows/ci.yml`) must be green on the pull request. Report
what you actually ran and what it printed; do not claim tests passed if you
did not run them.
