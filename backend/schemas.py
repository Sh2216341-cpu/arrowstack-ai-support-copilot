"""Pydantic schemas for REST API validation and structured Gemini JSON outputs."""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from backend.config import TICKET_CATEGORIES, TICKET_PRIORITIES, TICKET_STATUSES


# ---------------------------------------------------------------------------
# Auth schemas
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


class UserProfile(BaseModel):
    email: str
    name: str
    role: str


class LoginResponse(BaseModel):
    token: str
    user: UserProfile


# ---------------------------------------------------------------------------
# Ticket schemas
# ---------------------------------------------------------------------------
class TicketCreate(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=150)
    customer_email: str = Field(..., min_length=5, max_length=200)
    subject: str = Field(..., min_length=3, max_length=300)
    description: str = Field(..., min_length=10, max_length=5000)
    category: str = Field(default="General Enquiries")
    priority: str = Field(default="Medium")

    @field_validator("customer_email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return v

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in TICKET_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(TICKET_CATEGORIES)}")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        if v not in TICKET_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(TICKET_PRIORITIES)}")
        return v


class TicketUpdate(BaseModel):
    category: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in TICKET_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(TICKET_CATEGORIES)}")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in TICKET_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(TICKET_PRIORITIES)}")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in TICKET_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(TICKET_STATUSES)}")
        return v


# ---------------------------------------------------------------------------
# Structured AI Output Schemas (validated strictly before saving/returning)
# ---------------------------------------------------------------------------
class TicketAnalysisOutput(BaseModel):
    """Structured output returned by Gemini for Ticket Analysis."""

    customer_intent: str = Field(..., min_length=2, max_length=300)
    main_issue: str = Field(..., min_length=5, max_length=1000)
    category: Literal[
        "Technical Support",
        "Billing & Payments",
        "Account Issues",
        "Product Information",
        "General Enquiries",
    ]
    sentiment: Literal["Positive", "Neutral", "Negative"]
    sentiment_reason: str = Field(default="", max_length=500)
    priority: Literal["Low", "Medium", "High", "Critical"]
    priority_reason: str = Field(default="", max_length=500)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    required_action: str = Field(..., min_length=5, max_length=1000)
    missing_information: list[str] = Field(default_factory=list, max_length=8)
    escalation_required: bool = Field(default=False)
    escalation_reason: str = Field(default="", max_length=500)


class SentimentAnalysisOutput(BaseModel):
    sentiment: Literal["Positive", "Neutral", "Negative"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    emotional_indicators: list[str] = Field(default_factory=list)
    recommended_tone: str = Field(..., max_length=200)
    reasoning: str = Field(..., max_length=500)


class PriorityClassificationOutput(BaseModel):
    priority: Literal["Low", "Medium", "High", "Critical"]
    sla_target_hours: int = Field(..., ge=1, le=72)
    urgency_factors: list[str] = Field(default_factory=list)
    reasoning: str = Field(..., max_length=500)


class SupportResponseOutput(BaseModel):
    """Structured output returned by Gemini for Knowledge-Grounded Response Generation."""

    subject_line: str = Field(..., min_length=3, max_length=300)
    response_body: str = Field(..., min_length=20, max_length=6000)
    tone: str = Field(default="Professional & Empathetic", max_length=100)
    confidence_level: Literal["High", "Medium", "Low"]
    kb_grounded: bool = Field(...)
    uncertainty_flag: bool = Field(default=False)
    escalation_required: bool = Field(default=False)
    escalation_notes: str = Field(default="", max_length=600)
    cited_documents: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)


class QualityEvaluationOutput(BaseModel):
    """Structured output returned by Gemini LLM-as-a-Judge evaluation."""

    relevance: float = Field(..., ge=1.0, le=5.0)
    factual_consistency: float = Field(..., ge=1.0, le=5.0)
    kb_grounding: float = Field(..., ge=1.0, le=5.0)
    completeness: float = Field(..., ge=1.0, le=5.0)
    professional_tone: float = Field(..., ge=1.0, le=5.0)
    response_accuracy: float = Field(..., ge=1.0, le=5.0)
    hallucination_detected: bool = Field(default=False)
    passed: bool = Field(...)
    strengths: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    improvement_suggestion: str = Field(default="", max_length=800)


# ---------------------------------------------------------------------------
# AI & Review Request Schemas
# ---------------------------------------------------------------------------
class GenerateResponseRequest(BaseModel):
    tone_override: Optional[str] = Field(default=None, max_length=100)
    agent_instructions: Optional[str] = Field(default=None, max_length=800)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    auto_analyze: bool = Field(default=True)


class ReviewEditRequest(BaseModel):
    edited_text: str = Field(..., min_length=10, max_length=8000)
    comments: Optional[str] = Field(default="", max_length=1000)


class ReviewDecisionRequest(BaseModel):
    action: Literal["approve", "reject", "pending"]
    edited_text: Optional[str] = Field(default=None, max_length=8000)
    comments: Optional[str] = Field(default="", max_length=1000)


class KBSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=10)


class SettingsUpdateRequest(BaseModel):
    rag_top_k: Optional[int] = Field(default=None, ge=1, le=10)
    rag_min_similarity: Optional[float] = Field(default=None, ge=0.0, le=0.95)
    chunk_size: Optional[int] = Field(default=None, ge=200, le=2000)
    chunk_overlap: Optional[int] = Field(default=None, ge=0, le=500)
    default_tone: Optional[str] = Field(default=None, max_length=100)
    gemini_model: Optional[str] = Field(default=None, max_length=100)


class EvalRunRequest(BaseModel):
    mode: Literal["rag_only", "full_gemini"] = Field(default="rag_only")
    max_cases: Optional[int] = Field(default=None, ge=1, le=50)
    run_label: Optional[str] = Field(default=None, max_length=150)


# Generic API envelope helper
class APIResponse(BaseModel):
    ok: bool = True
    message: str = "OK"
    data: Any = None
    created_at: Optional[datetime] = None
