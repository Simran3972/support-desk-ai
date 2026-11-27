from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..agent import agent
from ..db import get_db
from ..errors import AppError
from ..models import Message, Order, Ticket, User
from ..schemas import (EscalationOut, MessageIn, MessageOut, TicketCreate, TicketDetail, TicketOut, TicketUpdate)
from ..security import current_user, is_staff, staff_user
from ..services.audit import audit

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def _ticket_out(t: Ticket) -> TicketOut:
    out = TicketOut.model_validate(t)
    out.customer_name = t.customer.name
    return out


def _get(db: Session, user: User, ticket_id: int) -> Ticket:
    t = db.get(Ticket, ticket_id)
    if not t or (not is_staff(user) and t.customer_id != user.id):
        raise AppError(404, "not_found", "Ticket not found.")  # 404, not 403: don't reveal it exists
    return t


def esc_out(db: Session, e) -> EscalationOut:
    out = EscalationOut.model_validate(e)
    t = db.get(Ticket, e.ticket_id)
    out.ticket_subject, out.customer_name, out.order_id = t.subject, t.customer.name, t.order_id
    if e.refund_id:
        from ..models import Refund
        out.refund_amount = db.get(Refund, e.refund_id).amount
    return out


@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(body: TicketCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if is_staff(user):
        raise AppError(403, "forbidden", "Only customers can create tickets.")
    if body.order_id is not None:
        o = db.get(Order, body.order_id)
        if not o or o.customer_id != user.id:
            raise AppError(404, "order_not_found", "Order not found.")
    t = Ticket(customer_id=user.id, **body.model_dump())
    db.add(t)
    db.flush()
    db.add(Message(ticket_id=t.id, sender_type="customer", content=body.description))
    db.add(Message(ticket_id=t.id, sender_type="agent", content="Thanks, your ticket is created. Ask me about your order, "
                   "a refund or our return policy right here in the chat."))
    audit(db, user.id, "ticket_created", "ticket", t.id)
    db.commit()
    return _ticket_out(t)


@router.get("", response_model=list[TicketOut])
def list_tickets(
    status: Literal["open", "in_progress", "waiting_customer", "escalated", "resolved", "closed"] | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    category: Literal["refund", "delivery", "product", "payment", "other"] | None = None,
    q: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    query = db.query(Ticket)
    if not is_staff(user):
        query = query.filter(Ticket.customer_id == user.id)
    if status:
        query = query.filter(Ticket.status == status)
    if priority:
        query = query.filter(Ticket.priority == priority)
    if category:
        query = query.filter(Ticket.category == category)
    if q:
        like = f"%{q[:100]}%"
        query = query.filter(or_(Ticket.subject.ilike(like), Ticket.description.ilike(like)))
    return [_ticket_out(t) for t in query.order_by(Ticket.id.desc()).limit(200).all()]


@router.get("/{ticket_id}", response_model=TicketDetail)
def ticket_detail(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = _get(db, user, ticket_id)
    staff = is_staff(user)
    msgs = [MessageOut.model_validate(m) for m in t.messages if staff or m.sender_type != "internal_note"]
    data = _ticket_out(t).model_dump()
    data.update(messages=msgs, refunds=t.refunds, escalations=[esc_out(db, e) for e in t.escalations] if staff else [])
    return TicketDetail.model_validate(data)


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(ticket_id: int, body: TicketUpdate, db: Session = Depends(get_db), staff: User = Depends(staff_user)):
    t = _get(db, staff, ticket_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(t, k, v)
    audit(db, staff.id, "ticket_updated", "ticket", t.id, str(body.model_dump(exclude_none=True)))
    db.commit()
    return _ticket_out(t)


@router.post("/{ticket_id}/messages", response_model=list[MessageOut], status_code=201)
def post_message(ticket_id: int, body: MessageIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = _get(db, user, ticket_id)
    if is_staff(user):
        m = Message(ticket_id=t.id, sender_type="staff", content=body.content)
        db.add(m)
        if t.status in ("open", "waiting_customer"):
            t.status = "in_progress"
        db.commit()
        return [m]
    if t.status == "closed":
        raise AppError(409, "ticket_closed", "This ticket is closed. Please open a new one.")
    mine = Message(ticket_id=t.id, sender_type="customer", content=body.content)
    db.add(mine)
    db.commit()  # saved first, so it is never lost if the assistant fails
    db.refresh(t)
    try:
        reply = agent.respond(db, user, t, body.content)
    except Exception:
        db.rollback()
        raise AppError(502, "assistant_unavailable", "Your message was saved, but the assistant is unavailable right now. Please try again.")
    return [mine, reply]


@router.post("/{ticket_id}/notes", response_model=MessageOut, status_code=201)
def add_note(ticket_id: int, body: MessageIn, db: Session = Depends(get_db), staff: User = Depends(staff_user)):
    t = _get(db, staff, ticket_id)
    m = Message(ticket_id=t.id, sender_type="internal_note", content=body.content)
    db.add(m)
    audit(db, staff.id, "internal_note_added", "ticket", t.id)
    db.commit()
    return m
