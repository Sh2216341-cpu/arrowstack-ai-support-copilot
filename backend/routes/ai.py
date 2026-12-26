"""AI analysis & knowledge-grounded response generation API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.ai import prompts
from backend.ai.analyzer import (
    analyze_sentiment_standalone,
    analyze_ticket_with_gemini,
    classify_priority_standalone,
    generate_grounded_response,
)
from backend.ai.gemini_client import GeminiConfigurationError, GeminiGenerationError
from backend.database import get_db
from backend.models import Ticket
from backend.schemas import GenerateResponseRequest
from backend.services.kb_service import kb_service
from backend.services.review_service import serialize_response
from backend.services.ticket_service import serialize_analysis
from backend.utils.security import get_current_agent

router = APIRouter(prefix="/api/ai", tags=["AI Copilot"])


@router.post("/tickets/{ticket_id}/analyze")
def run_ticket_analysis(
    ticket_id: int,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        analysis = analyze_ticket_with_gemini(db, ticket, actor=agent["name"])
        return {"analysis": serialize_analysis(analysis)}
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except GeminiGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/tickets/{ticket_id}/sentiment")
def run_sentiment_check(ticket_id: int, db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        res, meta = analyze_sentiment_standalone(ticket.subject, ticket.description, db=db)
        return {"sentiment": res.model_dump(), "meta": {"model": meta["model_name"], "ms": meta["generation_time_ms"]}}
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except GeminiGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/tickets/{ticket_id}/priority")
def run_priority_check(ticket_id: int, db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        res, meta = classify_priority_standalone(ticket.subject, ticket.description, db=db)
        return {"priority": res.model_dump(), "meta": {"model": meta["model_name"], "ms": meta["generation_time_ms"]}}
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except GeminiGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/tickets/{ticket_id}/generate")
def generate_ticket_response(
    ticket_id: int,
    payload: GenerateResponseRequest = GenerateResponseRequest(),
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    try:
        ai_resp = generate_grounded_response(
            db,
            ticket,
            kb_service=kb_service,
            top_k=payload.top_k,
            tone_override=payload.tone_override,
            agent_instructions=payload.agent_instructions,
            auto_analyze=payload.auto_analyze,
            actor=agent["name"],
        )
        return {
            "response": serialize_response(ai_resp, include_logs=True, include_ticket=True),
            "analysis": serialize_analysis(ticket.analyses[0]) if ticket.analyses else None,
        }
    except GeminiConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except GeminiGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.get("/prompts")
def list_prompt_templates():
    """Return read-only metadata of prompt templates for mentor transparency."""
    return {
        "version": prompts.PROMPT_VERSION,
        "templates": [
            {"id": "ticket_analysis", "name": "Ticket Analysis", "purpose": "Structured intent, issue, category, sentiment, priority, keywords & escalation."},
            {"id": "sentiment_analysis", "name": "Sentiment Analysis", "purpose": "Emotional tone detection with confidence & recommended reply tone."},
            {"id": "priority_classification", "name": "Priority Classification", "purpose": "SLA-aligned urgency triage (Low/Medium/High/Critical)."},
            {"id": "response_generation", "name": "Knowledge-Grounded Response Generation", "purpose": "Drafts polite replies citing approved KB docs and flagging uncertainty."},
            {"id": "quality_evaluation", "name": "Response Quality Evaluation", "purpose": "LLM-as-a-Judge auditing grounding, accuracy, tone, and hallucination."},
        ],
    }
