# Security Policy

## Reporting a Vulnerability

If you discover a security issue in this repository, do not open a public issue with sensitive details.
Report it privately via GitHub Security Advisories on this repository.

## Secret & Data Handling

- Never commit `.env` files or real `OPENAI_API_KEY` values.
- Customer request bodies are treated as untrusted input and are not logged in full.
- Before sending live customer traffic to third-party LLM providers in production, apply PII redaction and gateway-level authentication/rate limiting.
