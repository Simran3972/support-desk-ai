"""Same concurrency scenarios on PostgreSQL (row lock via SELECT ... FOR UPDATE).

Skipped unless PG_TEST_URL points at an EMPTY, disposable database, e.g.
  postgresql+psycopg2://support:support_password@localhost:5432/supportdesk_test
WARNING: this test runs `alembic downgrade base` then `upgrade head` on that database.
"""
import os
import threading
import time

import pytest

PG_URL = os.getenv("PG_TEST_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="set PG_TEST_URL to run the PostgreSQL concurrency tests")

if PG_URL:
    from alembic import command
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models import AuditEvent, Escalation, EscalationDecision, Refund, User
    from app.services import payments, refunds as svc
    from app.seed import seed
    from tests.concurrency_helpers import (
        live_total,
        make_order,
        refund_rows,
        run_concurrent,
        run_concurrent_approvals,
    )
    from tests.conftest import alembic_cfg


@pytest.fixture(scope="module")
def pg():
    cfg = alembic_cfg(PG_URL)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    engine = create_engine(PG_URL, pool_size=20)
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory() as s:
        seed(s)
        uid = s.query(User).filter_by(email="alice@shopdemo.com").one().id
    yield factory, uid
    engine.dispose()


def test_pg_simultaneous_partial_refunds_cannot_exceed_total(pg):
    factory, uid = pg
    with factory() as s:
        oid = make_order(s, uid, 2499)
    results = run_concurrent(factory, uid, [{"order_id": oid, "amount": 1000, "key": f"pg-{i}"} for i in range(12)])
    outcomes = [r["outcome"] for r in results]
    assert outcomes.count("processed") == 2 and outcomes.count("rejected") == 10, outcomes
    assert live_total(factory, oid) == 2000 and refund_rows(factory, oid) == 2


def test_pg_same_idempotency_key_creates_one_refund(pg):
    factory, uid = pg
    with factory() as s:
        oid = make_order(s, uid, 2499)
    results = run_concurrent(factory, uid, [{"order_id": oid, "amount": 1000, "key": "pg-same"} for _ in range(12)])
    outcomes = [r["outcome"] for r in results]
    assert outcomes.count("processed") == 1 and outcomes.count("duplicate") == 11, outcomes
    assert refund_rows(factory, oid) == 1


def test_pg_simultaneous_staff_approvals_trigger_one_payout_and_decision(pg, monkeypatch):
    factory, uid = pg
    with factory() as session:
        user = session.get(User, uid)
        order_id = make_order(session, uid, 10000)
        result = svc.request_refund(session, user, order_id, 6000, "approval concurrency test")
        assert result["outcome"] == "escalated"
        escalation_id = session.query(Escalation).filter_by(refund_id=result["refund"].id).one().id
        refund_id = result["refund"].id
        staff_id = session.query(User).filter_by(email="support@shopdemo.com").one().id

    payouts = []
    payout_lock = threading.Lock()

    def simulate_payout(amount, order_id):
        time.sleep(0.05)
        with payout_lock:
            payouts.append((amount, order_id))
        return "SIM-CONCURRENT"

    monkeypatch.setattr(payments, "simulate_payout", simulate_payout)
    results = run_concurrent_approvals(factory, staff_id, escalation_id)

    assert sum(result is None for result in results) == 1
    assert sum("already" in (result or "").lower() for result in results) == 1
    assert len(payouts) == 1
    with factory() as session:
        refund = session.get(Refund, refund_id)
        escalation = session.get(Escalation, escalation_id)
        assert refund.status == "approved" and refund.payment_ref == "SIM-CONCURRENT"
        assert escalation.decision == "approved"
        assert session.query(EscalationDecision).filter_by(escalation_id=escalation_id).count() == 1
        assert session.query(AuditEvent).filter_by(
            event_type="refund_approved", resource_type="refund", resource_id=refund_id,
        ).count() == 1
