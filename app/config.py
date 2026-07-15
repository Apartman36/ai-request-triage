from functools import lru_cache

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ai-request-triage"
    mock_mode: bool = False

    openai_api_key: SecretStr | None = None
    openai_base_url: AnyHttpUrl = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openrouter_http_referer: str | None = None
    openrouter_app_title: str = "ai-request-triage"

    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    human_review_confidence_threshold: float = Field(default=0.65, ge=0, le=1)

    @property
    def chat_completions_url(self) -> str:
        return f"{str(self.openai_base_url).rstrip('/')}/chat/completions"

    @property
    def provider_configured(self) -> bool:
        return self.mock_mode or self.openai_api_key is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
