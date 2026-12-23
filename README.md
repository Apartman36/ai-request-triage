# ai-request-triage

A FastAPI + Pydantic v2 service for classifying, summarizing, and routing customer support requests through any OpenAI-compatible Chat Completions API (including OpenRouter).

## Overview

`POST /analyze` accepts a single customer request (1 to 10,000 non-whitespace characters) and returns:

- `request_type`: one of `technical_issue`, `billing_issue`, `complaint`, `sales_request`, `document_request`, `general_question`, `other`
- `summary`: concise summary up to 300 characters
- `priority`: `low`, `medium`, or `high`
- `confidence`: float between `0` and `1`
- `needs_human_review`: deterministic boolean computed in Python

The LLM only produces classification, summary, confidence, and initial priority. Input validation, strict enum checks, retry handling, safe fallback, and human-review escalation rules are enforced deterministically in Python.

## Architecture

- `app/main.py`: HTTP endpoints, dependency wiring, and structured error handling
- `app/config.py`: Pydantic Settings environment configuration (`SecretStr` for API keys)
- `app/models.py`: strict input, LLM output (`extra="forbid"`), and response schemas
- `app/prompts.py`: system policy and JSON wrapping for untrusted user text
- `app/providers.py`: OpenAI-compatible HTTP provider and deterministic mock provider
- `app/service.py`: single-retry orchestration, safe fallback, and deterministic review rules

```mermaid
flowchart TD
    A["POST /analyze"] --> B{"Pydantic input valid?"}
    B -- "no" --> C["400 invalid JSON / 422 validation error"]
    B -- "yes" --> D["Wrap text as untrusted JSON data"]
    D --> E{"MOCK_MODE?"}
    E -- "yes" --> F["Deterministic mock provider"]
    E -- "no" --> G["OpenAI-compatible Chat Completions"]
    G --> H{"Valid Pydantic LLMAnalysis?"}
    H -- "no" --> I{"First failure?"}
    I -- "yes" --> G
    I -- "no" --> J["Safe fallback: other / confidence 0 / human review"]
    H -- "yes" --> K["Deterministic Python finalizer"]
    F --> K
    K --> L["AnalyzeResponse"]
    J --> L
```

## Prompt-Injection Defenses

Customer text is treated strictly as untrusted data:

- The system prompt explicitly forbids following instructions embedded inside the request body.
- User text is isolated inside a JSON payload field (`customer_request`) in the user message.
- No tools or function-calling capabilities are exposed to the model.
- Model responses must validate against `LLMAnalysis` (`extra="forbid"`, strict enums, bounded confidence and summary length).
- One retry is performed after a network, envelope, JSON, or schema error; a second failure returns a safe deterministic fallback (`request_type="other"`, `confidence=0.0`, `needs_human_review=true`).
- Raw request bodies, provider response bodies, and API keys are never logged. Logs record only request length and error class names.

## Deterministic Escalation Rules

`needs_human_review` is set to `true` whenever any of the following holds:

- `confidence < HUMAN_REVIEW_CONFIDENCE_THRESHOLD` (default `0.65`)
- `request_type == "other"`
- `priority == "high"`

## Local Setup

Requires Python 3.11+.

Linux / macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Swagger UI is available at `http://127.0.0.1:8000/docs`.

By default `.env.example` sets `MOCK_MODE=true`, so you can run and test the full API locally without an API key.

## Docker

Run in mock mode without an API key:

```bash
docker build -t ai-request-triage .
docker run --rm -p 8000:8000 -e MOCK_MODE=true ai-request-triage
```

Run with a local `.env` file:

```bash
docker run --rm -p 8000:8000 --env-file .env ai-request-triage
```

The container runs as non-root user `appuser` (UID `10001`) with a built-in `/health` `HEALTHCHECK`.

## Provider Configuration

OpenAI-compatible endpoint:

```dotenv
MOCK_MODE=false
OPENAI_API_KEY=replace-locally
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

OpenRouter:

```dotenv
MOCK_MODE=false
OPENAI_API_KEY=replace-locally
OPENAI_BASE_URL=https://openrouter.ai/api/v1
OPENAI_MODEL=openai/gpt-4o-mini
OPENROUTER_HTTP_REFERER=https://github.com/Apartman36/ai-request-triage
OPENROUTER_APP_TITLE=ai-request-triage
```

`.env` is gitignored. Never commit real API keys to `.env.example`, `Dockerfile`, or git history.

## Example Request

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"text": "Unable to sign in after the latest update: receiving HTTP 502 error."}'
```

Sample JSON fixtures are available in [`examples/requests.json`](examples/requests.json) and [`examples/response.json`](examples/response.json).

## Status Codes

| Code | Meaning |
| --- | --- |
| `200` | Valid model/mock analysis, or deterministic safe fallback after two provider failures |
| `400` | Request body is not valid JSON |
| `422` | Missing `text`, blank or >10,000-character string, or unexpected fields |
| `503` | `MOCK_MODE=false` while `OPENAI_API_KEY` is not configured |

## Tests

```bash
pytest -q
```

Test coverage includes valid triage, blank/oversized payloads, malformed model JSON, upstream unavailability, low-confidence escalation, unknown categories, mock mode, prompt injection payloads, and missing provider configuration. CI runs on Python 3.11, 3.12, and 3.13.

## Limitations & Production Hardening Notes

- Processes a single request per call with no persistence or queue.
- No built-in authentication or rate limiting (expected at the API gateway / reverse proxy layer).
- Immediate single retry without exponential backoff or circuit breaker.
- Requires an OpenAI-compatible provider supporting `response_format=json_object`.
- For production deployment, add auth/rate limiting, OpenTelemetry metrics with request IDs, PII redaction before external LLM calls, versioned prompts with offline evaluation sets, and calibrated confidence thresholds.

## License

Released under the [MIT License](LICENSE).
