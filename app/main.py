import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.models import AnalyzeRequest, AnalyzeResponse, HealthResponse
from app.providers import (
    AnalysisProvider,
    MockAnalysisProvider,
    OpenAIChatCompletionsProvider,
    ProviderConfigurationError,
)
from app.service import TriageService


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    provider: AnalysisProvider | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    analysis_provider = provider or (
        MockAnalysisProvider()
        if app_settings.mock_mode
        else OpenAIChatCompletionsProvider(app_settings)
    )

    app = FastAPI(
        title=app_settings.app_name,
        version="1.0.0",
        description="Local prototype for customer request classification and summarization.",
    )
    app.state.settings = app_settings
    app.state.triage_service = TriageService(analysis_provider, app_settings)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        errors = [
            {
                "location": list(error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        is_invalid_json = any(error["type"] == "json_invalid" for error in exc.errors())
        status_code = status.HTTP_400_BAD_REQUEST if is_invalid_json else status.HTTP_422_UNPROCESSABLE_ENTITY
        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": "invalid_json" if is_invalid_json else "validation_error",
                    "message": (
                        "Request body is not valid JSON."
                        if is_invalid_json
                        else "Request validation failed."
                    ),
                    "details": errors,
                }
            },
        )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            mock_mode=app_settings.mock_mode,
            provider_configured=app_settings.provider_configured,
        )

    @app.post("/analyze", response_model=AnalyzeResponse, tags=["analysis"])
    async def analyze(payload: AnalyzeRequest) -> AnalyzeResponse:
        # Only input length is logged; never log the full untrusted request.
        logger.info("Analyze request accepted (text_length=%s)", len(payload.text))
        service: TriageService = app.state.triage_service
        try:
            return await service.analyze(payload.text)
        except ProviderConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "LLM provider is not configured. Set OPENAI_API_KEY or enable MOCK_MODE."
                ),
            ) from exc

    return app


app: Any = create_app()
