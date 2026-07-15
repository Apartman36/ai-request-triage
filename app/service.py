import logging

from app.config import Settings
from app.models import AnalyzeResponse, LLMAnalysis, Priority, RequestType
from app.providers import AnalysisProvider, ProviderConfigurationError, ProviderError


logger = logging.getLogger(__name__)


class TriageService:
    """Coordinates retry and deterministic final-response rules."""

    _MAX_ATTEMPTS = 2

    def __init__(self, provider: AnalysisProvider, settings: Settings) -> None:
        self._provider = provider
        self._review_threshold = settings.human_review_confidence_threshold

    async def analyze(self, text: str) -> AnalyzeResponse:
        for attempt in range(1, self._MAX_ATTEMPTS + 1):
            try:
                model_result = await self._provider.analyze(text)
                return self._finalize(model_result)
            except ProviderConfigurationError:
                raise
            except ProviderError as exc:
                # Log no exception message: upstream bodies can echo customer data.
                logger.warning(
                    "LLM analysis attempt %s/%s failed (%s)",
                    attempt,
                    self._MAX_ATTEMPTS,
                    type(exc).__name__,
                )

        return self._fallback()

    def _finalize(self, result: LLMAnalysis) -> AnalyzeResponse:
        needs_review = (
            result.confidence < self._review_threshold
            or result.request_type is RequestType.OTHER
            or result.priority is Priority.HIGH
        )
        return AnalyzeResponse(
            request_type=result.request_type,
            summary=result.summary,
            priority=result.priority,
            confidence=result.confidence,
            needs_human_review=needs_review,
        )

    @staticmethod
    def _fallback() -> AnalyzeResponse:
        return AnalyzeResponse(
            request_type=RequestType.OTHER,
            summary="Не удалось надёжно проанализировать обращение.",
            priority=Priority.MEDIUM,
            confidence=0.0,
            needs_human_review=True,
        )
