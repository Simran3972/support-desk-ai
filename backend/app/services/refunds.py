"""Refund business rules. The backend is the final authority - the LLM only suggests.

Partial refunds are allowed: an order can have several refunds as long as the sum of the
LIVE ones (pending_review, processed, approved) never exceeds the order total.

Concurrency design (see docs/DATABASE_SCHEMA.md):
  1. The order row is locked inside the transaction BEFORE the balance is read.
       PostgreSQL: SELECT ... FOR UPDATE on the order row (row lock, other orders unaffected).
       SQLite:     no row locks exist, so a no-op UPDATE takes the database write lock; other
                   writers wait (busy timeout, WAL mode) until this transaction ends.
  2. The balance is computed from the refunds table under that lock, never from client/LLM input.
  3. The idempotency key is re-checked under the lock; refunds.idempotency_key is also UNIQUE,
     so even a bug here cannot create a second row for the same key.
"""
import hashlib
from datetime import date

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Escalation, EscalationDecision, Message, Order, Refund, Ticket, User
from . import payments
from .audit import audit
from .policy import search_return_policy

LIVE_STATUSES = ("pending_review", "processed", "approved")
_CENT = 0.005  # tolerance for float money comparisons (amounts are rounded to 2 decimals)


def _result(outcome: str, message: str, refund: Refund | None = None, code: str | None = None, ticket_id=None):
    return {"outcome": outcome, "message": message, "refund": refund, "code": code or outcome, "ticket_id": ticket_id}


def refunded_total(db: Session, order_id: int) -> float:
    """Sum of live refunds for an order, read from the database (trusted)."""
    total = db.execute(select(func.coalesce(func.sum(Refund.amount), 0))
                       .where(Refund.order_id == order_id, Refund.status.in_(LIVE_STATUSES))).scalar()
    return round(float(total or 0), 2)


def refundable_balance(db: Session, order: Order) -> float:
    return round(float(order.total_amount) - refunded_total(db, order.id), 2)


def lock_order(db: Session, order_id: int) -> Order | None:
    """Serialise all refund work for one order until the current transaction ends."""
    if db.get_bind().dialect.name == "postgresql":
        return db.execute(select(Order).where(Order.id == order_id).with_for_update()
                          .execution_options(populate_existing=True)).scalar_one_or_none()
    db.execute(text("UPDATE orders SET id = id WHERE id = :i"), {"i": order_id})  # takes the SQLite write lock
    return db.get(Order, order_id, populate_existing=True)


def lock_escalation(db: Session, escalation_id: int) -> Escalation | None:
    """Serialize decisions and refresh any escalation already loaded in this session."""
    if db.get_bind().dialect.name == "postgresql":
        return db.execute(
            select(Escalation).where(Escalation.id == escalation_id).with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
    db.execute(text("UPDATE escalations SET id = id WHERE id = :i"), {"i": escalation_id})
    return db.get(Escalation, escalation_id, populate_existing=True)


def _find_by_key(db: Session, key: str) -> Refund | None:
    return db.execute(select(Refund).where(Refund.idempotency_key == key)).scalars().first()


def _escalate_unverified_order(
    db: Session,
    user: User,
    order_id: int,
    reason: str,
    ticket_id: int | None,
) -> dict:
    message = "We couldn't find or verify that order for your account. Your request has been sent to support for review."
    summary = "Refund request needs manual order verification; no order ownership was assumed."
    if ticket_id is not None:
        ticket = db.get(Ticket, ticket_id)
        if not ticket or ticket.customer_id != user.id:
            return _result("not_found", "I couldn't find that order on your account.")
    else:
        ticket = Ticket(
            customer_id=user.id,
            subject="Refund request needs order verification",
            description=reason[:2000],
            category="refund",
            status="open",
            priority="medium",
        )
        db.add(ticket)
        db.flush()
        ticket_id = ticket.id

    db.add(Message(
        ticket_id=ticket_id,
        sender_type="customer",
        content=f"Refund request for order ID {order_id}: {reason}"[:2000],
    ))
    create_escalation(
        db,
        ticket_id,
        summary,
        priority="high",
        actor_id=user.id,
        audit_detail="refund_order_verification_required",
    )
    return _result("escalated", message, ticket_id=ticket_id)


def request_refund(db: Session, user: User, order_id: int, amount: float | None, reason: str,
                   ticket_id: int | None = None, idempotency_key: str | None = None, today: date | None = None) -> dict:
    """outcome is one of: processed, escalated, duplicate, rejected, not_found, error.

    A supplied `amount` is an untrusted partial-refund request. If omitted, the full remaining
    refundable balance is calculated from database records while the order lock is held.
    The return window is inclusive: delivered N days ago is allowed when N <= window days.
    """
    today = today or date.today()
    if amount is not None:
        amount = round(float(amount), 2)
    raw = idempotency_key or f"auto:{order_id}:{amount if amount is not None else 'full'}"
    key = hashlib.sha256(f"{user.id}:{raw}".encode()).hexdigest()[:64]

    existing = _find_by_key(db, key)
    if existing:
        return _result("duplicate", f"A refund request for this order already exists (status: {existing.status}).", existing)

    order = db.get(Order, order_id)
    if not order or order.customer_id != user.id:  # same answer for missing and someone else's order
        return _escalate_unverified_order(db, user, order_id, reason, ticket_id)
    order_pk = order.id

    try:
        order = lock_order(db, order_pk)  # everything below runs serialised per order
        if order is None:
            db.rollback()
            return _result("not_found", "I couldn't find that order on your account.")

        existing = _find_by_key(db, key)  # a concurrent request with the same key may have just committed
        if existing:
            db.rollback()
            return _result("duplicate", f"A refund request for this order already exists (status: {existing.status}).", existing)

        def reject(code: str, msg: str):
            audit(db, user.id, "refund_rejected", "order", order.id, code)
            db.commit()
            return _result("rejected", msg, code=code)

        if amount is not None and amount <= 0:
            return reject("invalid_amount", "The refund amount must be greater than zero.")
        if order.status != "delivered" or not order.delivery_date:
            return reject("not_delivered", f"Order #{order.id} is '{order.status}'. Refunds can only be requested after delivery.")
        policy = search_return_policy(order.category)
        if not policy["refundable"]:
            return reject("not_refundable", f"Items in the '{policy['category']}' category are not refundable under our policy.")
        days = (today - order.delivery_date).days
        if days > policy["return_window_days"]:  # inclusive: day N of an N-day window is still allowed
            return reject("window_expired", f"Order #{order.id} was delivered {days} days ago. "
                          f"The {policy['category']} return window is {policy['return_window_days']} days, so this refund can't be processed.")

        already = refunded_total(db, order.id)
        balance = round(float(order.total_amount) - already, 2)
        if balance <= _CENT:
            return reject("already_refunded", f"Order #{order.id} has already been fully refunded or has a refund awaiting review.")
        if amount is None:
            amount = balance
        if amount > balance + _CENT:
            return reject("exceeds_balance", f"The most that can still be refunded for order #{order.id} is Rs {balance:,.2f}.")

        if not ticket_id:
            t = Ticket(customer_id=user.id, order_id=order.id, subject=f"Refund request for order #{order.id}",
                       description=reason, category="refund", status="open", priority="medium")
            db.add(t)
            db.flush()
            ticket_id = t.id
        # Cumulative on purpose: splitting one large refund into small partial refunds must not
        # bypass the human-review limit.
        escalate = (already + amount) > settings.escalation_limit + _CENT
        refund = Refund(order_id=order.id, ticket_id=ticket_id, amount=amount, reason=reason, requested_by=user.id,
                        status="pending_review" if escalate else "processed", idempotency_key=key)
        db.add(refund)
        db.flush()  # the UNIQUE idempotency key rejects a duplicate BEFORE the payment simulator is called
        if not escalate:
            refund.payment_ref = payments.simulate_payout(amount, order.id)  # simulated gateway only
        audit(db, user.id, "refund_requested", "refund", refund.id, f"amount={amount}", {"order_id": order.id, "amount": amount})
        if escalate:
            t = db.get(Ticket, ticket_id)
            t.status, t.priority = "escalated", "high"
            summary = (f"Refund of Rs {amount:,.2f} for order #{order.id} ({order.item_name}, {order.category}) "
                       f"brings total refunds for this order to Rs {already + amount:,.2f}, above the "
                       f"Rs {settings.escalation_limit:,.0f} auto-approval limit. Reason: {reason}")
            esc = Escalation(ticket_id=ticket_id, refund_id=refund.id, summary=summary, priority="high")
            db.add(esc)
            db.flush()
            audit(db, user.id, "escalation_created", "escalation", esc.id, "refund_above_limit")
            db.commit()
            return _result("escalated", "This refund is above Rs 5,000, so a support agent must review it.", refund, ticket_id=ticket_id)
        audit(db, user.id, "refund_processed", "refund", refund.id, refund.payment_ref or "")
        db.commit()
        return _result("processed", "Refund processed.", refund, ticket_id=ticket_id)
    except IntegrityError:
        db.rollback()
        again = _find_by_key(db, key)
        if again:
            return _result("duplicate", f"A refund request for this order already exists (status: {again.status}).", again)
        return _result("error", "The refund could not be saved. Nothing was charged or refunded.")
    except (payments.PaymentError, SQLAlchemyError):
        db.rollback()
        return _result("error", "The refund could not be completed because of a system problem. No refund was made.")


def create_escalation(
    db: Session,
    ticket_id: int,
    summary: str,
    priority: str = "medium",
    actor_id: int | None = None,
    audit_detail: str = "human_requested",
) -> Escalation:
    t = db.get(Ticket, ticket_id)
    if audit_detail == "refund_order_verification_required":
        existing = (
            db.query(Escalation)
            .filter_by(ticket_id=ticket_id, refund_id=None, decision="pending", summary=summary[:2000])
            .first()
        )
        if existing:
            return existing
    esc = Escalation(ticket_id=ticket_id, summary=summary[:2000], priority=priority)
    db.add(esc)
    t.status = "escalated"
    t.priority = priority
    db.flush()
    audit(db, actor_id, "escalation_created", "escalation", esc.id, audit_detail)
    db.commit()
    return esc


def decide_escalation(db: Session, staff: User, esc: Escalation, decision: str, note: str | None):
    """decision: approve | reject | more_info. Returns an error message string or None."""
    if decision not in ("approve", "reject", "more_info"):
        return "Invalid escalation decision."

    esc = lock_escalation(db, esc.id)
    if esc is None:
        db.rollback()
        return "Escalation not found."
    if esc.decision in ("approved", "rejected"):
        db.rollback()
        return "This case already has a final decision."
    note = note.strip() if note and note.strip() else None
    if decision == "reject" and note is None:
        db.rollback()
        return "A nonblank reason is required to reject this case."
    ticket = db.get(Ticket, esc.ticket_id)
    refund = None
    if esc.refund_id:
        if db.get_bind().dialect.name == "postgresql":
            refund = db.execute(
                select(Refund).where(Refund.id == esc.refund_id).with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        else:
            refund = db.get(Refund, esc.refund_id, populate_existing=True)
        if refund is None:
            db.rollback()
            return "The refund record could not be found."
        if refund.status != "pending_review":
            db.rollback()
            return "This refund has already been decided."
    esc.assigned_to, esc.internal_note = staff.id, note
    note_txt = f" Note from support: {note}" if note else ""
    if decision == "approve":
        if refund:
            try:
                refund.payment_ref = payments.simulate_payout(refund.amount, refund.order_id)
            except payments.PaymentError:
                db.rollback()
                return "Payment service failed. The refund was NOT approved. Please try again."
            refund.status, refund.reviewed_by = "approved", staff.id
        esc.decision, ticket.status = "approved", "resolved"
        text = f"Good news: your refund has been approved.{note_txt}"
    elif decision == "reject":
        if refund:
            refund.status, refund.reviewed_by, refund.rejection_reason = "rejected", staff.id, note
        esc.decision, ticket.status = "rejected", "resolved"
        text = f"Your refund request was reviewed and could not be approved.{note_txt}"
    else:
        esc.decision, ticket.status = "more_info", "waiting_customer"
        text = f"Support needs more information to review your case.{note_txt}"
    db.add(Message(ticket_id=ticket.id, sender_type="system", content=text))
    db.add(EscalationDecision(escalation_id=esc.id, decided_by=staff.id, decision=esc.decision, note=note))
    audit(db, staff.id, f"escalation_{esc.decision}", "escalation", esc.id, decision)
    if refund and decision in ("approve", "reject"):
        audit(
            db,
            staff.id,
            f"refund_{esc.decision}",
            "refund",
            refund.id,
            metadata={"escalation_id": esc.id},
        )
    db.commit()
    return None
