"""Ticket management service."""

import json
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.models import ActivityLog, Ticket, TicketAnalysis
from backend.schemas import TicketCreate, TicketUpdate
from backend.utils.sanitizer import detect_prompt_injection


def generate_ticket_code(db: Session) -> str:
    """Generate sequential readable code like ASC-1001."""
    last = db.query(Ticket.id).order_by(Ticket.id.desc()).first()
    next_num = (last[0] if last else 0) + 1001
    return f"ASC-{next_num}"


def create_ticket(db: Session, payload: TicketCreate, actor: str = "Support Agent") -> Ticket:
    """Create a new support ticket and run prompt-injection pre-screening."""
    flagged, reasons = detect_prompt_injection(f"{payload.subject}\n{payload.description}")
    ticket = Ticket(
        ticket_code=generate_ticket_code(db),
        customer_name=payload.customer_name.strip(),
        customer_email=payload.customer_email.strip().lower(),
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        category=payload.category,
        priority=payload.priority,
        status="Escalated" if flagged else "Open",
        is_synthetic=True,
        injection_flagged=flagged,
        injection_notes="; ".join(reasons) if flagged else None,
    )
    db.add(ticket)
    db.flush()
    db.add(
        ActivityLog(
            event_type="ticket_created",
            title=f"New ticket {ticket.ticket_code}: {ticket.subject[:60]}",
            description=f"{ticket.category} · {ticket.priority} priority"
            + (" · ⚠ Security flag detected" if flagged else ""),
            actor=actor,
            ticket_id=ticket.id,
        )
    )
    db.commit()
    db.refresh(ticket)
    return ticket


def list_tickets(
    db: Session,
    *,
    search: Optional[str] = None,
    category: Optional[str] = None,
    priority: Optional[str] = None,
    status: Optional[str] = None,
) -> list[Ticket]:
    """Query tickets with optional search and exact filters."""
    q = db.query(Ticket)
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Ticket.ticket_code.ilike(term),
                Ticket.customer_name.ilike(term),
                Ticket.customer_email.ilike(term),
                Ticket.subject.ilike(term),
                Ticket.description.ilike(term),
            )
        )
    if category and category != "All":
        q = q.filter(Ticket.category == category)
    if priority and priority != "All":
        q = q.filter(Ticket.priority == priority)
    if status and status != "All":
        q = q.filter(Ticket.status == status)
    return q.order_by(Ticket.created_at.desc()).all()


def update_ticket(db: Session, ticket: Ticket, payload: TicketUpdate, actor: str = "Support Agent") -> Ticket:
    changes = []
    if payload.category is not None and payload.category != ticket.category:
        changes.append(f"category → {payload.category}")
        ticket.category = payload.category
    if payload.priority is not None and payload.priority != ticket.priority:
        changes.append(f"priority → {payload.priority}")
        ticket.priority = payload.priority
    if payload.status is not None and payload.status != ticket.status:
        changes.append(f"status → {payload.status}")
        ticket.status = payload.status
    if changes:
        db.add(
            ActivityLog(
                event_type="ticket_updated",
                title=f"Updated {ticket.ticket_code}",
                description=", ".join(changes),
                actor=actor,
                ticket_id=ticket.id,
            )
        )
    db.commit()
    db.refresh(ticket)
    return ticket


def serialize_analysis(a: TicketAnalysis | None) -> dict | None:
    if a is None:
        return None
    try:
        keywords = json.loads(a.keywords_json or "[]")
    except json.JSONDecodeError:
        keywords = []
    try:
        missing = json.loads(a.missing_information_json or "[]")
    except json.JSONDecodeError:
        missing = []
    return {
        "id": a.id,
        "ticket_id": a.ticket_id,
        "customer_intent": a.customer_intent,
        "main_issue": a.main_issue,
        "suggested_category": a.suggested_category,
        "sentiment": a.sentiment,
        "sentiment_reason": a.sentiment_reason,
        "suggested_priority": a.suggested_priority,
        "priority_reason": a.priority_reason,
        "keywords": keywords,
        "required_action": a.required_action,
        "missing_information": missing,
        "escalation_required": a.escalation_required,
        "escalation_reason": a.escalation_reason,
        "model_name": a.model_name,
        "generation_time_ms": a.generation_time_ms,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def serialize_ticket(t: Ticket, include_details: bool = False) -> dict:
    latest_analysis = t.analyses[0] if t.analyses else None
    latest_response = t.responses[0] if t.responses else None
    data = {
        "id": t.id,
        "ticket_code": t.ticket_code,
        "customer_name": t.customer_name,
        "customer_email": t.customer_email,
        "subject": t.subject,
        "description": t.description,
        "category": t.category,
        "priority": t.priority,
        "status": t.status,
        "is_synthetic": t.is_synthetic,
        "injection_flagged": t.injection_flagged,
        "injection_notes": t.injection_notes,
        "sentiment": latest_analysis.sentiment if latest_analysis else None,
        "response_count": len(t.responses),
        "latest_review_status": latest_response.review_status if latest_response else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }
    if include_details:
        from backend.services.review_service import serialize_response

        data["latest_analysis"] = serialize_analysis(latest_analysis)
        data["analyses"] = [serialize_analysis(a) for a in t.analyses]
        data["responses"] = [serialize_response(r, include_logs=True) for r in t.responses]
    return data
