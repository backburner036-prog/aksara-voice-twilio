# Aksara Voice — FAQ

## What is this?

Bilingual (Bahasa Indonesia / English) AI phone receptionist for Indonesian small businesses, built on Twilio ConversationRelay.

## Who made it?

AKAS (Aksara Labs). See the README for the full story and credits.

## How do I check it works?

Run the project check from the repository root:

```bash
python -m compileall aksara main.py
```

CI runs the same path on every pull request.

## Is it safe to use with real money / real data?

Twilio/LLM credentials belong in a local .env only (see .env.example), never in the repo or chat. Callers are real people: do not log or publish call recordings/transcripts with personal data.

## Can I copy or modify it?

Check the `LICENSE` file in this repository; it states the terms. Keep the
copyright and licence notices when you reuse the code.

## Where do I report a bug or ask for a feature?

Open a GitHub issue using the templates in `.github/ISSUE_TEMPLATE/`.
Never paste secrets or personal data into an issue.
