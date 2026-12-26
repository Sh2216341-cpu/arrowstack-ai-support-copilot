"""SQLAlchemy ORM models for AI Customer Support Copilot."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Ticket(Base):
    """Customer support ticket."""

    __tablename__ = "tickets"

    id = Column(Integer, primary_key=True, index=True)
    ticket_code = Column(String(32), unique=True, index=True, nullable=False)
    customer_name = Column(String(150), nullable=False)
    customer_email = Column(String(200), nullable=False, index=True)
    subject = Column(String(300), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(80), nullable=False, default="General Enquiries", index=True)
    priority = Column(String(40), nullable=False, default="Medium", index=True)
    status = Column(String(40), nullable=False, default="Open", index=True)
    is_synthetic = Column(Boolean, default=True, nullable=False)
    injection_flagged = Column(Boolean, default=False, nullable=False)
    injection_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    analyses = relationship(
        "TicketAnalysis", back_populates="ticket", cascade="all, delete-orphan", order_by="TicketAnalysis.created_at.desc()"
    )
    responses = relationship(
        "AIResponse", back_populates="ticket", cascade="all, delete-orphan", order_by="AIResponse.created_at.desc()"
    )


class TicketAnalysis(Base):
    """Structured AI analysis of a customer ticket."""

    __tablename__ = "ticket_analyses"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_intent = Column(String(300), nullable=False)
    main_issue = Column(Text, nullable=False)
    suggested_category = Column(String(80), nullable=False)
    sentiment = Column(String(40), nullable=False)
    sentiment_score = Column(Float, nullable=True)
    sentiment_reason = Column(Text, nullable=True)
    suggested_priority = Column(String(40), nullable=False)
    priority_reason = Column(Text, nullable=True)
    keywords_json = Column(Text, nullable=False, default="[]")
    required_action = Column(Text, nullable=False)
    missing_information_json = Column(Text, nullable=False, default="[]")
    escalation_required = Column(Boolean, default=False, nullable=False)
    escalation_reason = Column(Text, nullable=True)
    model_name = Column(String(100), nullable=False)
    generation_time_ms = Column(Float, nullable=True)
    raw_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    ticket = relationship("Ticket", back_populates="analyses")


class KBDocument(Base):
    """Approved knowledge base document ingested into ChromaDB."""

    __tablename__ = "kb_documents"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    stored_path = Column(String(500), nullable=False)
    title = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False, default="General")
    file_type = Column(String(20), nullable=False)  # pdf, txt
    file_size_bytes = Column(Integer, nullable=False, default=0)
    content_hash = Column(String(64), nullable=False, index=True)
    chunk_count = Column(Integer, nullable=False, default=0)
    char_count = Column(Integer, nullable=False, default=0)
    status = Column(String(40), nullable=False, default="Indexed")  # Indexed, Error
    is_sample = Column(Boolean, default=False, nullable=False)
    uploaded_by = Column(String(150), nullable=False, default="System")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIResponse(Base):
    """Generated AI support draft subject to mandatory human review."""

    __tablename__ = "ai_responses"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    analysis_id = Column(Integer, ForeignKey("ticket_analyses.id", ondelete="SET NULL"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    generated_text = Column(Text, nullable=False)
    edited_text = Column(Text, nullable=True)
    final_text = Column(Text, nullable=False)  # edited_text if present else generated_text
    subject_line = Column(String(300), nullable=True)
    tone = Column(String(80), nullable=True)
    confidence_level = Column(String(40), nullable=False, default="Medium")  # High, Medium, Low
    kb_grounded = Column(Boolean, default=True, nullable=False)
    uncertainty_flag = Column(Boolean, default=False, nullable=False)
    escalation_required = Column(Boolean, default=False, nullable=False)
    escalation_notes = Column(Text, nullable=True)
    sources_json = Column(Text, nullable=False, default="[]")
    model_name = Column(String(100), nullable=False)
    generation_time_ms = Column(Float, nullable=True)
    review_status = Column(String(40), nullable=False, default="Pending Review", index=True)
    reviewer_name = Column(String(150), nullable=True)
    reviewer_comments = Column(Text, nullable=True)
    ready_to_send = Column(Boolean, default=False, nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    ticket = relationship("Ticket", back_populates="responses")
    review_logs = relationship(
        "ReviewLog", back_populates="response", cascade="all, delete-orphan", order_by="ReviewLog.created_at.desc()"
    )


class ReviewLog(Base):
    """Immutable audit log of every human review decision or edit."""

    __tablename__ = "review_logs"

    id = Column(Integer, primary_key=True, index=True)
    response_id = Column(Integer, ForeignKey("ai_responses.id", ondelete="CASCADE"), nullable=False, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(60), nullable=False)  # Generated, Edited, Approved, Rejected, Marked Ready to Send
    previous_status = Column(String(40), nullable=True)
    new_status = Column(String(40), nullable=False)
    reviewer_name = Column(String(150), nullable=False)
    comments = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    response = relationship("AIResponse", back_populates="review_logs")


class EvaluationRun(Base):
    """Stored results from running the evaluation suite."""

    __tablename__ = "evaluation_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_label = Column(String(150), nullable=False)
    mode = Column(String(40), nullable=False)  # full_gemini, rag_only
    model_name = Column(String(100), nullable=True)
    total_cases = Column(Integer, nullable=False, default=0)
    passed_cases = Column(Integer, nullable=False, default=0)
    failed_cases = Column(Integer, nullable=False, default=0)
    overall_score = Column(Float, nullable=False, default=0.0)
    relevance_score = Column(Float, nullable=True)
    factual_consistency_score = Column(Float, nullable=True)
    kb_grounding_score = Column(Float, nullable=True)
    completeness_score = Column(Float, nullable=True)
    professional_tone_score = Column(Float, nullable=True)
    accuracy_score = Column(Float, nullable=True)
    retrieval_hit_rate = Column(Float, nullable=True)
    results_json = Column(Text, nullable=False, default="[]")
    recommendations_json = Column(Text, nullable=False, default="[]")
    duration_ms = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ActivityLog(Base):
    """Recent activity feed shown on the Dashboard."""

    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(60), nullable=False)  # ticket_created, ai_analyzed, response_generated, approved, rejected, kb_uploaded, eval_run
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    actor = Column(String(120), nullable=False, default="System")
    ticket_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AppSetting(Base):
    """Persistent non-secret application settings editable from the Settings page."""

    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
