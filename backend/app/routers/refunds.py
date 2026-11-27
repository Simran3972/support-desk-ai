from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Escalation, Ticket, User, Refund
from ..schemas import DecisionIn, EscalationOut, RefundIn, RefundOut, RefundResult
from ..security import current_user, is_staff, staff_user
from ..services import refunds as svc
from .tickets import esc_out

router = APIRouter(prefix="/api", tags=["refunds"])
HTTP = {"processed": 201, "escalated": 202, "duplicate": 200}


@router.post("/refunds", response_model=RefundResult)
def create_refund(body: RefundIn, response: Response, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if is_staff(user):
        raise AppError(403, "forbidden", "Only customers can request refunds.")
    if body.ticket_id:
        t = db.get(Ticket, body.ticket_id)
        if not t or t.customer_id != user.id:
            raise AppError(404, "not_found", "Ticket not found.")
    res = svc.request_refund(db, user, body.order_id, body.amount, body.reason, body.ticket_id, body.idempotency_key)
    if res["outcome"] in HTTP:
        response.status_code = HTTP[res["outcome"]]
        return RefundResult(outcome=res["outcome"], message=res["message"], refund=res["refund"], ticket_id=res["ticket_id"])
    status = {"not_found": 404, "rejected": 422, "error": 502}[res["outcome"]]
    raise AppError(status, res["code"], res["message"])


@router.get("/refunds", response_model=list[RefundOut])
def list_refunds(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(Refund)
    if not is_staff(user):
        q = q.filter(Refund.requested_by == user.id)
    return q.order_by(Refund.id.desc()).all()


@router.get("/escalations", response_model=list[EscalationOut])
def list_escalations(decision: str | None = None, db: Session = Depends(get_db), staff: User = Depends(staff_user)):
    q = db.query(Escalation)
    if decision:
        q = q.filter(Escalation.decision == decision)
    return [esc_out(db, e) for e in q.order_by(Escalation.id.desc()).all()]


@router.post("/escalations/{esc_id}/decision", response_model=EscalationOut)
def decide(esc_id: int, body: DecisionIn, db: Session = Depends(get_db), staff: User = Depends(staff_user)):
    esc = db.get(Escalation, esc_id)
    if not esc:
        raise AppError(404, "not_found", "Escalation not found.")
    err = svc.decide_escalation(db, staff, esc, body.decision, body.note)
    if err:
        if "already" in err:
            raise AppError(409, "decision_failed", err)
        if "reason is required" in err:
            raise AppError(422, "validation_error", err)
        raise AppError(502, "decision_failed", err)
    return esc_out(db, esc)
