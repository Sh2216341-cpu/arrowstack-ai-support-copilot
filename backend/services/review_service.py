"""Human-in-the-loop review workflow service.

Enforces mandatory review rules:
- AI drafts ALWAYS start in `Pending Review`
- Only `Approved` responses can be marked `ready_to_send = True`
- Every edit, approval, rejection, or state change is logged in `review_logs`
"""

import json
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.models import ActivityLog, AIResponse, ReviewLog, Ticket


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def edit_response(
    db: Session,
    ai_resp: AIResponse,
    edited_text: str,
    reviewer_name: str,
    comments: str = "",
) -> AIResponse:
    prev_status = ai_resp.review_status
    ai_resp.edited_text = edited_text.strip()
    ai_resp.final_text = ai_resp.edited_text
    # Editing an already rejected/approved draft sends it back for explicit confirmation
    if ai_resp.review_status == "Rejected":
        ai_resp.review_status = "Pending Review"
        ai_resp.ready_to_send = False
    ai_resp.reviewer_name = reviewer_name
    if comments:
        ai_resp.reviewer_comments = comments.strip()

    db.add(
        ReviewLog(
            response_id=ai_resp.id,
            ticket_id=ai_resp.ticket_id,
            action="Edited",
            previous_status=prev_status,
            new_status=ai_resp.review_status,
            reviewer_name=reviewer_name,
            comments=comments.strip() or "Agent edited the AI-generated draft.",
        )
    )
    db.commit()
    db.refresh(ai_resp)
    return ai_resp


def apply_review_decision(
    db: Session,
    ai_resp: AIResponse,
    *,
    action: str,
    reviewer_name: str,
    edited_text: str | None = None,
    comments: str = "",
) -> AIResponse:
    ticket = db.query(Ticket).filter(Ticket.id == ai_resp.ticket_id).first()
    prev_status = ai_resp.review_status

    if edited_text and edited_text.strip():
        ai_resp.edited_text = edited_text.strip()
        ai_resp.final_text = ai_resp.edited_text

    clean_comment = (comments or "").strip()

    if action == "approve":
        ai_resp.review_status = "Approved"
        ai_resp.ready_to_send = True
        ai_resp.reviewed_at = _utcnow()
        ai_resp.reviewer_name = reviewer_name
        ai_resp.reviewer_comments = clean_comment or "Approved for sending by human reviewer."
        log_action = "Approved"
        if ticket:
            ticket.status = "Resolved"
        event_type = "approved"
        event_title = f"Response approved for {ticket.ticket_code if ticket else ai_resp.ticket_id}"
    elif action == "reject":
        ai_resp.review_status = "Rejected"
        ai_resp.ready_to_send = False  # NEVER allow rejected response to be sent
        ai_resp.reviewed_at = _utcnow()
        ai_resp.reviewer_name = reviewer_name
        ai_resp.reviewer_comments = clean_comment or "Rejected during human review."
        log_action = "Rejected"
        if ticket:
            ticket.status = "In Progress"
        event_type = "rejected"
        event_title = f"Response rejected for {ticket.ticket_code if ticket else ai_resp.ticket_id}"
    elif action == "pending":
        ai_resp.review_status = "Pending Review"
        ai_resp.ready_to_send = False
        ai_resp.reviewer_name = reviewer_name
        ai_resp.reviewer_comments = clean_comment
        log_action = "Returned to Review"
        if ticket:
            ticket.status = "Pending Review"
        event_type = "review_updated"
        event_title = f"Response moved back to Pending Review ({ticket.ticket_code if ticket else ai_resp.ticket_id})"
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported review action: {action}")

    db.add(
        ReviewLog(
            response_id=ai_resp.id,
            ticket_id=ai_resp.ticket_id,
            action=log_action,
            previous_status=prev_status,
            new_status=ai_resp.review_status,
            reviewer_name=reviewer_name,
            comments=ai_resp.reviewer_comments,
        )
    )
    db.add(
        ActivityLog(
            event_type=event_type,
            title=event_title,
            description=ai_resp.reviewer_comments[:160],
            actor=reviewer_name,
            ticket_id=ai_resp.ticket_id,
        )
    )
    db.commit()
    db.refresh(ai_resp)
    return ai_resp


def mark_ready_to_send(db: Session, ai_resp: AIResponse, reviewer_name: str) -> AIResponse:
    """Only Approved responses may be marked ready to send. Never auto-sends."""
    if ai_resp.review_status != "Approved":
        raise HTTPException(
            status_code=400,
            detail="Only human-approved responses can be marked as ready to send.",
        )
    ai_resp.ready_to_send = True
    db.add(
        ReviewLog(
            response_id=ai_resp.id,
            ticket_id=ai_resp.ticket_id,
            action="Marked Ready to Send",
            previous_status=ai_resp.review_status,
            new_status=ai_resp.review_status,
            reviewer_name=reviewer_name,
            comments="Agent confirmed draft is ready for manual copy/send. (Auto-send is disabled.)",
        )
    )
    db.commit()
    db.refresh(ai_resp)
    return ai_resp


def serialize_response(r: AIResponse, include_logs: bool = False, include_ticket: bool = False) -> dict:
    try:
        sources = json.loads(r.sources_json or "[]")
    except json.JSONDecodeError:
        sources = []

    data = {
        "id": r.id,
        "ticket_id": r.ticket_id,
        "analysis_id": r.analysis_id,
        "version": r.version,
        "subject_line": r.subject_line,
        "generated_text": r.generated_text,
        "edited_text": r.edited_text,
        "final_text": r.final_text,
        "tone": r.tone,
        "confidence_level": r.confidence_level,
        "kb_grounded": r.kb_grounded,
        "uncertainty_flag": r.uncertainty_flag,
        "escalation_required": r.escalation_required,
        "escalation_notes": r.escalation_notes,
        "sources": sources,
        "model_name": r.model_name,
        "generation_time_ms": r.generation_time_ms,
        "review_status": r.review_status,
        "reviewer_name": r.reviewer_name,
        "reviewer_comments": r.reviewer_comments,
        "ready_to_send": r.ready_to_send,
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }
    if include_ticket and r.ticket:
        data["ticket"] = {
            "id": r.ticket.id,
            "ticket_code": r.ticket.ticket_code,
            "customer_name": r.ticket.customer_name,
            "customer_email": r.ticket.customer_email,
            "subject": r.ticket.subject,
            "description": r.ticket.description,
            "category": r.ticket.category,
            "priority": r.ticket.priority,
            "status": r.ticket.status,
            "injection_flagged": r.ticket.injection_flagged,
        }
    if include_logs:
        data["review_logs"] = [
            {
                "id": log.id,
                "action": log.action,
                "previous_status": log.previous_status,
                "new_status": log.new_status,
                "reviewer_name": log.reviewer_name,
                "comments": log.comments,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in r.review_logs
        ]
    return data
