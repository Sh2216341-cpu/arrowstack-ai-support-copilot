"""Response history & full audit trail routes."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import AIResponse, Ticket, TicketAnalysis
from backend.services.review_service import serialize_response
from backend.services.ticket_service import serialize_analysis

router = APIRouter(prefix="/api/history", tags=["History"])


@router.get("")
def get_response_history(
    search: Optional[str] = Query(default=None),
    review_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(AIResponse).join(Ticket, AIResponse.ticket_id == Ticket.id)
    if review_status and review_status != "All":
        q = q.filter(AIResponse.review_status == review_status)
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Ticket.ticket_code.ilike(term),
                Ticket.customer_name.ilike(term),
                Ticket.subject.ilike(term),
                Ticket.description.ilike(term),
                AIResponse.generated_text.ilike(term),
                AIResponse.edited_text.ilike(term),
                AIResponse.reviewer_comments.ilike(term),
            )
        )
    rows = q.order_by(AIResponse.created_at.desc()).all()
    history = []
    for r in rows:
        item = serialize_response(r, include_logs=True, include_ticket=True)
        analysis = (
            db.query(TicketAnalysis).filter(TicketAnalysis.id == r.analysis_id).first()
            if r.analysis_id
            else None
        )
        item["analysis"] = serialize_analysis(analysis)
        history.append(item)
    return {"history": history, "total": len(history)}
