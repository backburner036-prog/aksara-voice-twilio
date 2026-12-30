# Contributing to Aksara Voice

Thanks for looking. This is a small open project by AKAS (Aksara Labs).

## Ground rules

- Read `README.md` first; it is the source of truth for what this project is.
- Twilio/LLM credentials belong in a local .env only (see .env.example), never in the repo or chat. Callers are real people: do not log or publish call recordings/transcripts with personal data.
- Never commit secrets, tokens, keys, `.env` files, or personal data.
- Keep changes small and explain why in the pull request description.

## Before you open a pull request

Run the project check and make sure it passes:

```bash
python -m compileall aksara main.py
```

CI runs the same smoke/test path on every pull request. A red CI means the
change is not ready to merge yet.
