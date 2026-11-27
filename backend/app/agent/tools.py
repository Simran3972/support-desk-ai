"""The 4 tools the agent may use. Each one enforces ownership/rules itself."""
import re

from sqlalchemy.orm import Session

from ..models import Order, User
from ..services import refunds
from ..services.policy_retriever import RetrievalResult, get_policy_retriever


def get_order_details(db: Session, user: User, order_reference: int | str) -> dict | None:
    if type(order_reference) is int:
        o = db.get(Order, order_reference)
    elif isinstance(order_reference, str) and re.fullmatch(r"ORD-[A-Z0-9][A-Z0-9-]{0,27}", order_reference, re.I):
        o = db.query(Order).filter(Order.order_number == order_reference.upper()).first()
    else:
        o = None
    if not o or o.customer_id != user.id:
        return None  # same answer whether it doesn't exist or belongs to someone else
    return {"id": o.id, "status": o.status, "delivery_date": o.delivery_date, "category": o.category,
            "item_name": o.item_name, "total_amount": o.total_amount, "order_number": o.order_number}


def search_return_policy(query: str) -> RetrievalResult:
    return get_policy_retriever().retrieve(query)


def process_refund(db: Session, user: User, order_id: int, amount: float | None, reason: str, ticket_id: int) -> dict:
    requested_amount = "full" if amount is None else round(amount, 2)
    return refunds.request_refund(db, user, order_id, amount, reason, ticket_id=ticket_id,
                                  idempotency_key=f"agent:{ticket_id}:{order_id}:{requested_amount}")


def escalate_to_human(
    db: Session,
    ticket_id: int,
    summary: str,
    priority: str = "medium",
    actor_id: int | None = None,
    audit_detail: str = "human_requested",
):
    return refunds.create_escalation(db, ticket_id, summary, priority, actor_id, audit_detail)
