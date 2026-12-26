"""Dashboard analytics & recent activity routes."""

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.config import TICKET_CATEGORIES, TICKET_PRIORITIES, settings
from backend.database import get_db
from backend.models import ActivityLog, AIResponse, KBDocument, Ticket, TicketAnalysis
from backend.services.kb_service import kb_service

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/summary")
def get_dashboard_summary(db: Session = Depends(get_db)):
    total_tickets = db.query(Ticket).count()
    pending_tickets = (
        db.query(Ticket).filter(Ticket.status.in_(["Open", "In Progress", "Pending Review", "Escalated"])).count()
    )
    resolved_tickets = db.query(Ticket).filter(Ticket.status == "Resolved").count()
    flagged_tickets = db.query(Ticket).filter(Ticket.injection_flagged.is_(True)).count()

    total_ai_responses = db.query(AIResponse).count()
    pending_reviews = db.query(AIResponse).filter(AIResponse.review_status == "Pending Review").count()
    approved_responses = db.query(AIResponse).filter(AIResponse.review_status == "Approved").count()
    rejected_responses = db.query(AIResponse).filter(AIResponse.review_status == "Rejected").count()

    avg_gen_ms = db.query(func.avg(AIResponse.generation_time_ms)).scalar()
    avg_gen_seconds = round(float(avg_gen_ms) / 1000.0, 2) if avg_gen_ms else 0.0

    # Priority distribution
    priority_rows = dict(
        db.query(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority).all()
    )
    priority_distribution = {p: int(priority_rows.get(p, 0)) for p in TICKET_PRIORITIES}

    # Category distribution
    category_rows = dict(
        db.query(Ticket.category, func.count(Ticket.id)).group_by(Ticket.category).all()
    )
    category_distribution = {c: int(category_rows.get(c, 0)) for c in TICKET_CATEGORIES}

    # Sentiment distribution from latest analysis per ticket
    sentiment_rows = dict(
        db.query(TicketAnalysis.sentiment, func.count(TicketAnalysis.id))
        .group_by(TicketAnalysis.sentiment)
        .all()
    )
    sentiment_distribution = {
        "Positive": int(sentiment_rows.get("Positive", 0)),
        "Neutral": int(sentiment_rows.get("Neutral", 0)),
        "Negative": int(sentiment_rows.get("Negative", 0)),
    }

    kb_docs = db.query(KBDocument).count()
    kb_stats = kb_service.get_stats()

    activities = (
        db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(12).all()
    )

    return {
        "kpis": {
            "total_tickets": total_tickets,
            "pending_tickets": pending_tickets,
            "resolved_tickets": resolved_tickets,
            "flagged_tickets": flagged_tickets,
            "ai_generated_responses": total_ai_responses,
            "pending_reviews": pending_reviews,
            "approved_responses": approved_responses,
            "rejected_responses": rejected_responses,
            "avg_generation_time_ms": round(float(avg_gen_ms), 1) if avg_gen_ms else 0.0,
            "avg_generation_time_s": avg_gen_seconds,
            "kb_documents": kb_docs,
            "kb_chunks": kb_stats["total_chunks"],
        },
        "priority_distribution": priority_distribution,
        "category_distribution": category_distribution,
        "sentiment_distribution": sentiment_distribution,
        "system_status": {
            "gemini_configured": settings.is_gemini_configured,
            "gemini_model": settings.GEMINI_MODEL,
            "vector_backend": kb_stats["vector_backend"],
            "embedding_model": kb_stats["embedding_model"],
        },
        "recent_activity": [
            {
                "id": a.id,
                "event_type": a.event_type,
                "title": a.title,
                "description": a.description,
                "actor": a.actor,
                "ticket_id": a.ticket_id,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in activities
        ],
    }
