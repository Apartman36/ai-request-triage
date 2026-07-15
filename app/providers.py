import re
from typing import Protocol

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.models import LLMAnalysis, Priority, RequestType
from app.prompts import build_messages


class ProviderError(Exception):
    """A retryable provider or model-response error."""


class ProviderConfigurationError(Exception):
    """A non-retryable local configuration error."""


class AnalysisProvider(Protocol):
    async def analyze(self, text: str) -> LLMAnalysis: ...


class OpenAIChatCompletionsProvider:
    """Minimal OpenAI-compatible Chat Completions client."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    async def analyze(self, text: str) -> LLMAnalysis:
        if self._settings.openai_api_key is None:
            raise ProviderConfigurationError("OPENAI_API_KEY is not configured")

        headers = {
            "Authorization": (
                f"Bearer {self._settings.openai_api_key.get_secret_value()}"
            ),
            "Content-Type": "application/json",
        }
        if self._settings.openrouter_http_referer:
            headers["HTTP-Referer"] = self._settings.openrouter_http_referer
        if self._settings.openrouter_app_title:
            headers["X-Title"] = self._settings.openrouter_app_title

        payload = {
            "model": self._settings.openai_model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": build_messages(text),
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._settings.llm_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    self._settings.chat_completions_url,
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderError("Chat Completions API request failed") from exc

        try:
            envelope = response.json()
            content = envelope["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("message content is not a string")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Chat Completions API returned an invalid envelope") from exc

        try:
            return LLMAnalysis.model_validate_json(content)
        except ValidationError as exc:
            raise ProviderError("Model output failed schema validation") from exc


class MockAnalysisProvider:
    """Deterministic local stand-in for the LLM provider."""

    _CATEGORY_MARKERS: tuple[tuple[RequestType, tuple[str, ...]], ...] = (
        (
            RequestType.TECHNICAL_ISSUE,
            ("не работает", "ошиб", "сбой", "не могу войти", "error", "bug"),
        ),
        (
            RequestType.BILLING_ISSUE,
            ("оплат", "списан", "счёт", "счет", "refund", "возврат денег"),
        ),
        (
            RequestType.COMPLAINT,
            ("жалоб", "претензи", "недоволен", "ужасный сервис"),
        ),
        (
            RequestType.SALES_REQUEST,
            ("хочу купить", "цена", "тариф", "демо", "коммерческое предложение"),
        ),
        (
            RequestType.DOCUMENT_REQUEST,
            ("договор", "акт", "счёт-фактур", "счет-фактур", "копия документа"),
        ),
        (
            RequestType.GENERAL_QUESTION,
            ("как ", "где ", "когда ", "можно ли", "what ", "how "),
        ),
    )
    _HIGH_PRIORITY_MARKERS = (
        "срочно",
        "критич",
        "утечк",
        "безопасност",
        "двойное списание",
    )

    async def analyze(self, text: str) -> LLMAnalysis:
        normalized = text.casefold()
        request_type = RequestType.OTHER

        for category, markers in self._CATEGORY_MARKERS:
            if any(marker in normalized for marker in markers):
                request_type = category
                break

        if any(marker in normalized for marker in self._HIGH_PRIORITY_MARKERS):
            priority = Priority.HIGH
        elif request_type in {
            RequestType.TECHNICAL_ISSUE,
            RequestType.BILLING_ISSUE,
            RequestType.COMPLAINT,
        }:
            priority = Priority.MEDIUM
        else:
            priority = Priority.LOW

        confidence = 0.92 if request_type is not RequestType.OTHER else 0.55
        one_line = re.sub(r"\s+", " ", text).strip()
        summary = one_line if len(one_line) <= 180 else f"{one_line[:177].rstrip()}..."

        return LLMAnalysis(
            request_type=request_type,
            summary=summary,
            priority=priority,
            confidence=confidence,
        )
