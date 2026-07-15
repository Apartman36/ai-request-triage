# ai-request-triage

Локальный рабочий прототип API для классификации и краткой суммаризации текстовых обращений клиентов. Проект использует FastAPI, Pydantic v2 и любой OpenAI-compatible Chat Completions API; OpenRouter поддерживается через настройку base URL.

## Реализованный кейс

`POST /analyze` принимает одно обращение длиной от 1 до 10 000 символов и возвращает:

- тип обращения из фиксированного списка;
- резюме длиной не более 300 символов;
- приоритет `low`, `medium` или `high`;
- confidence от 0 до 1;
- детерминированный флаг `needs_human_review`.

LLM отвечает только за классификацию, summary, confidence и предварительную оценку priority. Входная валидация, допустимые enum-значения, повтор запроса, fallback и формирование финального ответа выполняются Python-кодом.

## Архитектура

Структура намеренно небольшая:

- `app/main.py` — HTTP-слой, dependency wiring и безопасные ошибки;
- `app/config.py` — env-конфигурация;
- `app/models.py` — входные, LLM и выходные Pydantic-схемы;
- `app/prompts.py` — системная политика и упаковка недоверенного текста;
- `app/providers.py` — OpenAI-compatible и mock providers;
- `app/service.py` — retry, fallback и детерминированные финальные правила.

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

## Защита от prompt injection

Пользовательский текст считается недоверенными данными:

- системный prompt явно запрещает исполнять инструкции из обращения;
- текст передаётся отдельным `user`-сообщением внутри JSON-поля `customer_request`;
- модель не получает tools;
- выход модели принимается только после строгой валидации `LLMAnalysis`;
- неизвестные категории, лишние поля, неверный confidence и summary длиннее 300 символов отклоняются;
- после первой ошибки выполняется ровно один повтор, после второй возвращается безопасный fallback.

Полная строка обращения и API-ключ не логируются. В лог попадает только длина текста и класс ошибки без тела ответа провайдера.

## Что работает

- `POST /analyze`;
- `GET /health`;
- OpenAI-compatible Chat Completions API;
- OpenRouter через `OPENAI_BASE_URL=https://openrouter.ai/api/v1`;
- строгая Pydantic v2-валидация входа и ответа модели;
- один retry при сетевой ошибке, неверном envelope, JSON или schema;
- безопасный fallback после второй ошибки;
- mock mode без API-ключа;
- понятные `400`, `422` и `503` ответы;
- Docker healthcheck;
- pytest-набор для happy path и отказоустойчивости;
- GitHub Actions для Python 3.11–3.13.

## Что замокано

При `MOCK_MODE=true` внешний LLM не вызывается. `MockAnalysisProvider` использует небольшие детерминированные словари маркеров, создаёт короткое summary и имитирует confidence. Это позволяет проверить HTTP API, валидацию и бизнес-flow локально, но не оценивает реальное качество модели.

## Запуск без Docker

Требуется Python 3.11+.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Swagger UI будет доступен по адресу `http://127.0.0.1:8000/docs`.

## Запуск через Docker

Mock mode без ключа:

```bash
docker build -t ai-request-triage .
docker run --rm -p 8000:8000 -e MOCK_MODE=true ai-request-triage
```

С локальным env-файлом:

```bash
docker run --rm -p 8000:8000 --env-file .env ai-request-triage
```

## Настройка реального провайдера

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

`.env` исключён из git. Не добавляйте реальные ключи в `.env.example`, Dockerfile или команды commit.

## Пример запроса

Входной JSON:

```json
{
  "text": "После обновления не могу войти в личный кабинет: появляется ошибка 502."
}
```

`curl`:

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"text":"После обновления не могу войти в личный кабинет: появляется ошибка 502."}'
```

Пример ответа:

```json
{
  "request_type": "technical_issue",
  "summary": "После обновления пользователь не может войти в личный кабинет из-за ошибки 502.",
  "priority": "medium",
  "confidence": 0.94,
  "needs_human_review": false
}
```

Дополнительные payload находятся в [`examples/requests.json`](examples/requests.json), пример результата — в [`examples/response.json`](examples/response.json).

## HTTP-коды и деградация

| Код | Когда возвращается |
| --- | --- |
| `200` | Валидный результат модели/mock или безопасный fallback после двух ошибок провайдера |
| `400` | Тело запроса не является корректным JSON |
| `422` | Нет `text`, строка пустая/длиннее 10 000 символов или есть лишние поля |
| `503` | `MOCK_MODE=false`, но `OPENAI_API_KEY` не настроен |

Недоступность уже настроенного API не превращает запрос в 5xx: сервис делает один retry и возвращает контролируемый fallback с `needs_human_review=true`.

## Тесты

```bash
pytest -q
```

Проверяются: валидное обращение, пустой и слишком длинный текст, невалидный JSON модели, недоступность API, низкий confidence, неизвестная категория, mock mode, prompt injection и отсутствие конфигурации провайдера.

## Ограничения

- прототип обрабатывает одно обращение за запрос и не хранит историю;
- качество реальной классификации зависит от выбранной модели;
- mock-классификатор предназначен только для разработки;
- нет auth, rate limiting, очередей и персистентности;
- retry выполняется сразу, без exponential backoff;
- `response_format=json_object` должен поддерживаться выбранным OpenAI-compatible провайдером;
- детерминированный fallback не содержит summary исходного текста, чтобы не выдавать непроверенный результат.

## Развитие для production

- добавить OAuth/API keys, rate limiting и лимиты размера на reverse proxy;
- ввести request ID, OpenTelemetry-метрики и структурированные логи без PII;
- хранить обращения и решения с шифрованием и политикой retention;
- добавить exponential backoff, circuit breaker и provider failover;
- версионировать prompts и собирать offline eval-набор;
- калибровать confidence на размеченных данных;
- добавить redaction PII до отправки внешнему провайдеру;
- развести runtime/dev dependencies и включить SAST/dependency scanning;
- использовать очереди для пакетной обработки и human-review dashboard.

## Лицензия

[MIT](LICENSE)
