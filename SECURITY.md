# Security Policy

## Reporting a vulnerability

Please report security issues privately through GitHub Security Advisories
for this repository (Security tab -> Report a vulnerability) instead of a
public issue. Include steps to reproduce and the impact you observed.

## Scope notes

Twilio/LLM credentials belong in a local .env only (see .env.example), never in the repo or chat. Callers are real people: do not log or publish call recordings/transcripts with personal data.

Do not include real credentials, private keys, or personal data in a report;
redact them and describe the shape of the problem instead.
