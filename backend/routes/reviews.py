"""Human-in-the-loop review workflow routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import AIResponse
from backend.schemas import ReviewDecisionRequest, ReviewEditRequest
from backend.services.review_service import (
    apply_review_decision,
    edit_response,
    mark_ready_to_send,
    serialize_response,
)
from backend.utils.security import get_current_agent

router = APIRouter(prefix="/api/reviews", tags=["Human Review"])


@router.get("")
def list_review_queue(
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(AIResponse)
    if status and status != "All":
        q = q.filter(AIResponse.review_status == status)
    items = q.order_by(AIResponse.created_at.desc()).all()
    counts = {
        "Pending Review": db.query(AIResponse).filter(AIResponse.review_status == "Pending Review").count(),
        "Approved": db.query(AIResponse).filter(AIResponse.review_status == "Approved").count(),
        "Rejected": db.query(AIResponse).filter(AIResponse.review_status == "Rejected").count(),
    }
    return {
        "items": [serialize_response(r, include_logs=True, include_ticket=True) for r in items],
        "counts": counts,
    }


@router.get("/{response_id}")
def get_review_item(response_id: int, db: Session = Depends(get_db)):
    item = db.query(AIResponse).filter(AIResponse.id == response_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Generated response not found.")
    return {"item": serialize_response(item, include_logs=True, include_ticket=True)}


@router.put("/{response_id}/edit")
def edit_draft(
    response_id: int,
    payload: ReviewEditRequest,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    item = db.query(AIResponse).filter(AIResponse.id == response_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Generated response not found.")
    updated = edit_response(db, item, payload.edited_text, agent["name"], payload.comments or "")
    return {"item": serialize_response(updated, include_logs=True, include_ticket=True)}


@router.post("/{response_id}/decision")
def review_decision(
    response_id: int,
    payload: ReviewDecisionRequest,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    item = db.query(AIResponse).filter(AIResponse.id == response_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Generated response not found.")
    updated = apply_review_decision(
        db,
        item,
        action=payload.action,
        reviewer_name=agent["name"],
        edited_text=payload.edited_text,
        comments=payload.comments or "",
    )
    return {"item": serialize_response(updated, include_logs=True, include_ticket=True)}


@router.post("/{response_id}/ready-to-send")
def set_ready_to_send(
    response_id: int,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    item = db.query(AIResponse).filter(AIResponse.id == response_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Generated response not found.")
    updated = mark_ready_to_send(db, item, agent["name"])
    return {
        "item": serialize_response(updated, include_logs=True, include_ticket=True),
        "notice": "Marked as ready to send. Automatic email delivery is intentionally disabled.",
    }
