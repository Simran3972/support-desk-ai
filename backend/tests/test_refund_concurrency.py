"""Simultaneous refund requests against SQLite (the local-development database).

Each worker uses its own session, like separate HTTP requests. SQLite serialises the writers with the
database write lock (see services.refunds.lock_order). PostgreSQL has its own variant in
test_refund_concurrency_postgres.py. An "error" outcome here would mean lock contention failed a
request; the tests treat that as a failure instead of hiding it.
"""
import threading
import time

from app.db import SessionLocal
from app.models import AuditEvent, Escalation, EscalationDecision, Refund, User
from app.services import payments, refunds as svc
from tests.concurrency_helpers import (
    live_total,
    make_order,
    refund_rows,
    run_concurrent,
    run_concurrent_approvals,
)

ALLOWED = {"processed", "escalated", "rejected", "duplicate"}


def _alice_id():
    with SessionLocal() as s:
        return s.query(User).filter_by(email="alice@shopdemo.com").one().id


def _staff_id():
    with SessionLocal() as s:
        return s.query(User).filter_by(email="support@shopdemo.com").one().id


def test_simultaneous_partial_refunds_cannot_exceed_order_total():
    uid = _alice_id()
    with SessionLocal() as s:
        oid = make_order(s, uid, 2499)
    jobs = [{"order_id": oid, "amount": 1000, "key": f"conc-{i}"} for i in range(8)]  # only 2 x 1000 fit in 2499
    results = run_concurrent(SessionLocal, uid, jobs)
    outcomes = [r["outcome"] for r in results]
    assert set(outcomes) <= ALLOWED, outcomes
    assert outcomes.count("processed") == 2 and outcomes.count("rejected") == 6, outcomes
    assert live_total(SessionLocal, oid) == 2000 <= 2499
    assert refund_rows(SessionLocal, oid) == 2


def test_simultaneous_requests_with_same_idempotency_key_create_one_refund():
    uid = _alice_id()
    with SessionLocal() as s:
        oid = make_order(s, uid, 2499)
    jobs = [{"order_id": oid, "amount": 1000, "key": "same-key"} for _ in range(8)]
    results = run_concurrent(SessionLocal, uid, jobs)
    outcomes = [r["outcome"] for r in results]
    assert set(outcomes) <= ALLOWED, outcomes
    assert outcomes.count("processed") == 1 and outcomes.count("duplicate") == 7, outcomes
    assert refund_rows(SessionLocal, oid) == 1


def test_simultaneous_requests_that_need_human_review_still_respect_the_total():
    uid = _alice_id()
    with SessionLocal() as s:
        oid = make_order(s, uid, 20000)
    jobs = [{"order_id": oid, "amount": 4000, "key": f"big-{i}"} for i in range(8)]  # 5 x 4000 fit in 20000
    results = run_concurrent(SessionLocal, uid, jobs)
    outcomes = [r["outcome"] for r in results]
    assert set(outcomes) <= ALLOWED, outcomes
    assert outcomes.count("rejected") == 3 and (outcomes.count("processed") + outcomes.count("escalated")) == 5, outcomes
    assert live_total(SessionLocal, oid) == 20000


def test_simultaneous_staff_approvals_trigger_one_payout_and_decision(monkeypatch):
    with SessionLocal() as session:
        user = session.query(User).filter_by(email="alice@shopdemo.com").one()
        order_id = make_order(session, user.id, 10000)
        result = svc.request_refund(session, user, order_id, 6000, "approval concurrency test")
        assert result["outcome"] == "escalated"
        escalation_id = session.query(Escalation).filter_by(refund_id=result["refund"].id).one().id
        refund_id = result["refund"].id

    payouts = []
    payout_lock = threading.Lock()

    def simulate_payout(amount, order_id):
        time.sleep(0.05)
        with payout_lock:
            payouts.append((amount, order_id))
        return "SIM-CONCURRENT"

    monkeypatch.setattr(payments, "simulate_payout", simulate_payout)
    results = run_concurrent_approvals(SessionLocal, _staff_id(), escalation_id)

    assert sum(result is None for result in results) == 1
    assert sum("already" in (result or "").lower() for result in results) == 1
    assert len(payouts) == 1
    with SessionLocal() as session:
        refund = session.get(Refund, refund_id)
        escalation = session.get(Escalation, escalation_id)
        assert refund.status == "approved" and refund.payment_ref == "SIM-CONCURRENT"
        assert escalation.decision == "approved"
        assert session.query(EscalationDecision).filter_by(escalation_id=escalation_id).count() == 1
        assert session.query(AuditEvent).filter_by(
            event_type="refund_approved", resource_type="refund", resource_id=refund_id,
        ).count() == 1
