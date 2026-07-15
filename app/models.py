from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RequestType(str, Enum):
    TECHNICAL_ISSUE = "technical_issue"
    BILLING_ISSUE = "billing_issue"
    COMPLAINT = "complaint"
    SALES_REQUEST = "sales_request"
    DOCUMENT_REQUEST = "document_request"
    GENERAL_QUESTION = "general_question"
    OTHER = "other"


class Priority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=10_000)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("text must contain at least one non-whitespace character")
        return stripped


class LLMAnalysis(BaseModel):
    """Strict schema for the untrusted model response."""

    model_config = ConfigDict(extra="forbid")

    request_type: RequestType
    summary: str = Field(min_length=1, max_length=300)
    priority: Priority
    confidence: float = Field(ge=0, le=1)


class AnalyzeResponse(LLMAnalysis):
    needs_human_review: bool


class HealthResponse(BaseModel):
    status: str
    mock_mode: bool
    provider_configured: bool
