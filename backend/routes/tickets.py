"""Ticket management REST API routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.config import TICKET_CATEGORIES, TICKET_PRIORITIES, TICKET_STATUSES
from backend.database import get_db
from backend.models import Ticket
from backend.schemas import TicketCreate, TicketUpdate
from backend.services.ticket_service import (
    create_ticket,
    list_tickets,
    serialize_ticket,
    update_ticket,
)
from backend.utils.security import get_current_agent

router = APIRouter(prefix="/api/tickets", tags=["Tickets"])


@router.get("/meta")
def get_ticket_meta():
    return {
        "categories": TICKET_CATEGORIES,
        "priorities": TICKET_PRIORITIES,
        "statuses": TICKET_STATUSES,
    }


@router.get("")
def get_tickets(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    items = list_tickets(db, search=search, category=category, priority=priority, status=status)
    return {"tickets": [serialize_ticket(t) for t in items], "total": len(items)}


@router.post("", status_code=201)
def create_new_ticket(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    ticket = create_ticket(db, payload, actor=agent["name"])
    return {"ticket": serialize_ticket(ticket, include_details=True)}


@router.get("/{ticket_id}")
def get_ticket_detail(ticket_id: int, db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return {"ticket": serialize_ticket(ticket, include_details=True)}


@router.patch("/{ticket_id}")
def patch_ticket(
    ticket_id: int,
    payload: TicketUpdate,
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    updated = update_ticket(db, ticket, payload, actor=agent["name"])
    return {"ticket": serialize_ticket(updated, include_details=True)}


@router.delete("/{ticket_id}")
def delete_ticket(ticket_id: int, db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    db.delete(ticket)
    db.commit()
    return {"ok": True, "message": "Ticket deleted."}
