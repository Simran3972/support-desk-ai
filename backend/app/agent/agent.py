"""Support agent: classify, call allowlisted backend tools, and answer from verified results."""
import logging

from sqlalchemy.orm import Session

from ..models import ConversationState, Message, Ticket, User
from ..services.audit import audit
from ..services.embeddings import EmbeddingError
from ..services.vector_store import VectorStoreError
from . import llm, tools

log = logging.getLogger("agent")
ASK_ORDER = "Sure, I can help with that. Please share your order number (for example ORD-101) or order ID (for example #1) so I can check it."
NO_POLICY_CONTEXT = (
    "I couldn't find sufficient relevant information in the indexed return policy to answer reliably. "
    "You can ask me to connect you with a human support agent."
)
POLICY_UNAVAILABLE = (
    "I can't access the indexed return policy right now, so I can't give a reliable answer. "
    "Please try again later or ask me to connect you with a human support agent."
)


def _get_state(db: Session, user: User, ticket: Ticket) -> ConversationState | None:
    if ticket.customer_id != user.id:
        raise ValueError("ticket does not belong to the current customer")
    state = db.query(ConversationState).filter_by(ticket_id=ticket.id).one_or_none()
    if state and state.customer_id != user.id:
        raise RuntimeError("conversation state owner does not match ticket owner")
    return state


def _save_state(
    db: Session,
    user: User,
    ticket: Ticket,
    *,
    intent: str | None,
    order_id: int | None,
    missing_information: list[str] | None = None,
    current_step: str | None,
) -> None:
    state = _get_state(db, user, ticket)
    if state is None:
        state = ConversationState(ticket_id=ticket.id, customer_id=user.id)
        db.add(state)
    state.intent = intent
    state.order_id = order_id
    state.missing_information = missing_information or []
    state.current_step = current_step
    db.flush()


def _save_state_after_committed_outcome(
    db: Session,
    user: User,
    ticket: Ticket,
    *,
    intent: str,
    order_id: int | None,
    current_step: str,
) -> str:
    try:
        _save_state(db, user, ticket, intent=intent, order_id=order_id, current_step=current_step)
        return ""
    except Exception as exc:
        db.rollback()
        log.error("conversation state persistence failed after backend outcome: %s", type(exc).__name__)
        return " The backend recorded the outcome, but I couldn't save this conversation step."


def _policy_reply(text: str) -> tuple[str, str]:
    try:
        result = tools.search_return_policy(text)
    except (EmbeddingError, VectorStoreError) as exc:
        log.warning("policy retrieval unavailable (%s)", type(exc).__name__)
        return POLICY_UNAVAILABLE, "policy_unavailable"
    if not result.has_context:
        return NO_POLICY_CONTEXT, "no_policy_context"

    chunks = result.to_dict()["chunks"]
    answer = llm.llm_policy_answer(text, chunks)
    sources = []
    for chunk in chunks:
        source, section = chunk.get("source"), chunk.get("section_title")
        label = f"{source} ({section})" if source and section else None
        if label and label not in sources:
            sources.append(label)
    if not sources:
        raise ValueError("retrieved policy context has no source metadata")
    return f"{answer}\n\nSources: {'; '.join(sources)}", "policy_answered"


def _fmt(o: dict) -> str:
    d = o["delivery_date"].strftime("%d %b %Y") if o["delivery_date"] else "not delivered yet"
    return f"Order #{o['id']} ({o['item_name']}): status {o['status']}, delivery {d}, total Rs {o['total_amount']:,.2f}."


def _run(db: Session, user: User, ticket: Ticket, text: str) -> str:
    plan = llm.llm_plan(text, [], ticket.order_id)
    intent = plan["intent"]
    oid = plan.get("order_id")
    order_number = plan.get("order_number")
    if intent == "unknown" and (oid is not None or order_number) and ticket.customer_id == user.id:
        state = _get_state(db, user, ticket)
        if state and state.current_step == "awaiting_order_reference" and state.intent in ("refund", "order_status"):
            intent = state.intent

    if intent == "injection":
        audit(db, user.id, "prompt_injection_blocked", "ticket", ticket.id)
        _save_state(db, user, ticket, intent="injection", order_id=None, current_step="blocked")
        return ("I can't change my rules, skip checks, or approve anything outside our policy. "
                "I can still help with an order status or a refund request. Please share your order number or ID.")
    if intent == "human":
        tools.escalate_to_human(db, ticket.id, f"Customer asked for a human. Last message: {text[:500]}", "medium", user.id)
        warning = _save_state_after_committed_outcome(
            db, user, ticket, intent="human", order_id=None, current_step="escalated",
        )
        return "I've passed your case to a human support agent. They will reply in this ticket." + warning
    if intent == "policy":
        reply, step = _policy_reply(text)
        _save_state(db, user, ticket, intent="policy", order_id=None, current_step=step)
        return reply
    if intent in ("refund", "order_status"):
        order_reference = order_number or oid
        if order_reference is None and not llm.has_order_reference_cue(text):
            order_reference = ticket.order_id
        if not order_reference:
            _save_state(
                db, user, ticket, intent=intent, order_id=None,
                missing_information=["order_reference"], current_step="awaiting_order_reference",
            )
            return ASK_ORDER
        order = tools.get_order_details(db, user, order_reference)
        if not order:
            if intent == "refund":
                tools.escalate_to_human(
                    db,
                    ticket.id,
                    "Refund request needs manual order verification; no order ownership was assumed.",
                    "high",
                    user.id,
                    "refund_order_verification_required",
                )
                warning = _save_state_after_committed_outcome(
                    db, user, ticket, intent=intent, order_id=None, current_step="refund_escalated",
                )
                return ("I couldn't find or verify that order ID for your account. "
                        "I've sent your request to a human support agent for review." + warning)
            _save_state(
                db, user, ticket, intent=intent, order_id=None,
                missing_information=["valid_order_reference"], current_step="awaiting_order_reference",
            )
            return "I couldn't find that order on your account. Please check the order ID and try again."
        oid = order["id"]
        if intent == "order_status":
            _save_state(db, user, ticket, intent=intent, order_id=oid, current_step="completed")
            return _fmt(order)
        amount = plan.get("amount")
        res = tools.process_refund(db, user, oid, amount, f"Customer requested via chat: {text[:300]}", ticket.id)
        refund = res["refund"]
        if res["outcome"] == "processed":
            warning = _save_state_after_committed_outcome(
                db, user, ticket, intent=intent, order_id=oid, current_step="refund_processed",
            )
            ticket.status = "resolved"
            return (f"Your refund of Rs {refund.amount:,.2f} for order #{oid} has been processed "
                    f"(reference {refund.payment_ref})." + warning)
        if res["outcome"] == "escalated":
            warning = _save_state_after_committed_outcome(
                db, user, ticket, intent=intent, order_id=oid, current_step="refund_escalated",
            )
            return (f"A refund of Rs {refund.amount:,.2f} is above Rs 5,000, so I can't approve it myself. "
                    "I've escalated it to a human agent with all the details. You'll see their decision here." + warning)
        if res["outcome"] == "rejected":
            warning = _save_state_after_committed_outcome(
                db, user, ticket, intent=intent, order_id=oid, current_step="refund_rejected",
            )
            ticket.status = "resolved"
            return res["message"] + warning
        if res["outcome"] == "duplicate":
            warning = _save_state_after_committed_outcome(
                db, user, ticket, intent=intent, order_id=oid, current_step="refund_duplicate",
            )
            return res["message"] + " I did not create a second refund." + warning
        if res["outcome"] == "not_found":
            _save_state(
                db, user, ticket, intent=intent, order_id=None,
                missing_information=["valid_order_reference"], current_step="awaiting_order_reference",
            )
            return "I couldn't find that order on your account. Please check the order ID and try again."
        raise RuntimeError("refund tool error")  # handled below: be honest + escalate
    _save_state(db, user, ticket, intent="unknown", order_id=None, current_step="awaiting_request")
    return ("I can help with order status, refunds and our return policy. "
            "Tell me what you need, for example: 'I want a refund for order #1001'.")


def respond(db: Session, user: User, ticket: Ticket, text: str) -> Message:
    if ticket.customer_id != user.id:
        raise ValueError("ticket does not belong to the current customer")
    try:
        _get_state(db, user, ticket)
        reply = _run(db, user, ticket, text)
    except llm.ProviderError:
        db.rollback()
        log.warning("AI provider unavailable; no automated action taken")
        try:
            tools.escalate_to_human(db, ticket.id, "AI provider unavailable; customer needs support.", "high", user.id)
            reply = ("Our AI assistant is temporarily unavailable. No automated action was taken. "
                     "Your message has been saved and sent to a support agent.")
        except Exception:
            db.rollback()
            reply = ("Our AI assistant is temporarily unavailable. No automated action was taken. "
                     "Your message has been saved; please try again shortly.")
        _persist_failure_state(db, user, ticket, "provider_unavailable")
    except Exception as e:
        db.rollback()
        log.error("agent tool failure: %s", type(e).__name__)
        try:
            tools.escalate_to_human(db, ticket.id, f"Automatic handling failed. Customer said: {text[:500]}", "high", user.id)
            reply = ("Sorry, something went wrong and I could not complete that. Nothing was changed. "
                     "I've sent your case to a human agent.")
        except Exception:
            db.rollback()
            reply = "Sorry, something went wrong and I could not complete that. Nothing was changed. Please try again shortly."
        _persist_failure_state(db, user, ticket, "turn_failed")
    ticket = db.get(Ticket, ticket.id)
    if ticket.status == "open":
        ticket.status = "in_progress"
    msg = Message(ticket_id=ticket.id, sender_type="agent", content=reply)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def _persist_failure_state(db: Session, user: User, ticket: Ticket, current_step: str) -> None:
    try:
        state = _get_state(db, user, ticket)
        _save_state(
            db, user, ticket,
            intent=state.intent if state else None,
            order_id=state.order_id if state else None,
            missing_information=state.missing_information if state else [],
            current_step=current_step,
        )
    except Exception as exc:
        db.rollback()
        log.error("conversation state persistence failed: %s", type(exc).__name__)
