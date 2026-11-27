from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import AuditEvent, Escalation, Order, Refund, User
from app.services import refunds as svc
from tests.concurrency_helpers import make_order


def alice(db):
    return db.query(User).filter_by(email="alice@shopdemo.com").one()


def test_multiple_partial_refunds_never_exceed_order_total(db):
    u = alice(db)  # order 1 = Rs 2,499
    assert svc.request_refund(db, u, 1, 1000, "part 1", idempotency_key="k1")["outcome"] == "processed"
    assert svc.request_refund(db, u, 1, 1000, "part 2", idempotency_key="k2")["outcome"] == "processed"
    over = svc.request_refund(db, u, 1, 1000, "too much", idempotency_key="k3")
    assert over["outcome"] == "rejected" and over["code"] == "exceeds_balance" and "499.00" in over["message"]
    assert svc.request_refund(db, u, 1, 499, "rest", idempotency_key="k4")["outcome"] == "processed"
    full = svc.request_refund(db, u, 1, 0.01, "one more", idempotency_key="k5")
    assert full["outcome"] == "rejected" and full["code"] == "already_refunded"
    assert svc.refunded_total(db, 1) == 2499
    assert db.query(Refund).count() == 3


def test_unspecified_refund_amount_uses_database_remaining_balance(client, db):
    from tests.conftest import login

    user = alice(db)
    first = svc.request_refund(db, user, 1, 1000, "partial refund", idempotency_key="partial-before-full")
    assert first["outcome"] == "processed"

    response = client.post(
        "/api/refunds",
        headers=login(client, "alice@shopdemo.com"),
        json={"order_id": 1, "reason": "Refund the remaining balance"},
    )

    assert response.status_code == 201
    assert response.json()["refund"]["amount"] == 1499
    assert svc.refunded_total(db, 1) == 2499


def test_customer_refund_list_contains_only_the_customers_own_refunds(client, db):
    from tests.conftest import login

    bob_user = db.query(User).filter_by(email="bob@shopdemo.com").one()
    bob_order_id = make_order(db, bob_user.id, 1000)
    result = svc.request_refund(db, bob_user, bob_order_id, 100, "Bob's refund")
    assert result["outcome"] == "processed"

    response = client.get("/api/refunds", headers=login(client, "alice@shopdemo.com"))

    assert response.status_code == 200
    assert all(item["id"] != result["refund"].id for item in response.json())


def test_amount_above_order_total_is_rejected_even_on_first_request(db):
    r = svc.request_refund(db, alice(db), 1, 999_999, "x", idempotency_key="big")
    assert r["outcome"] == "rejected" and r["code"] == "exceeds_balance"
    assert db.query(Refund).count() == 0


def test_rejected_refund_does_not_count_towards_balance(db):
    u = alice(db)
    first = svc.request_refund(db, u, 1, 2499, "all", idempotency_key="a")
    refund = db.get(Refund, first["refund"].id)
    refund.status = "rejected"
    db.commit()
    again = svc.request_refund(db, u, 1, 2499, "retry", idempotency_key="b")
    assert again["outcome"] == "processed"


def test_return_window_is_inclusive(db):
    u = alice(db)
    delivered = db.get(Order, 1).delivery_date  # electronics: 7-day window
    ok = svc.request_refund(db, u, 1, 100, "day 7", idempotency_key="d7", today=delivered + timedelta(days=7))
    assert ok["outcome"] == "processed"
    late = svc.request_refund(db, u, 1, 100, "day 8", idempotency_key="d8", today=delivered + timedelta(days=8))
    assert late["outcome"] == "rejected" and late["code"] == "window_expired"


def test_splitting_a_large_refund_cannot_bypass_human_review(db):
    u = alice(db)
    oid = make_order(db, u.id, 20000)
    a = svc.request_refund(db, u, oid, 3000, "p1", idempotency_key="s1")   # total 3,000 -> auto
    b = svc.request_refund(db, u, oid, 3000, "p2", idempotency_key="s2")   # total 6,000 -> review
    c = svc.request_refund(db, u, oid, 3000, "p3", idempotency_key="s3")   # total 9,000 -> review
    assert [a["outcome"], b["outcome"], c["outcome"]] == ["processed", "escalated", "escalated"]
    assert db.get(Refund, b["refund"].id).status == "pending_review" and db.get(Refund, b["refund"].id).payment_ref is None
    assert db.query(Escalation).filter_by(decision="pending").count() == 2


def test_database_rejects_legacy_agent_role(db):
    db.add(User(name="x", email="x@x.com", password_hash="h", role="agent"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_database_enforces_foreign_keys(db):
    db.add(Order(order_number="ORD-FK", customer_id=99999, status="placed", total_amount=1,
                 item_category="books", item_name="x"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_rejection_reason_and_decision_history_are_recorded(client, db):
    from tests.conftest import login
    alice_h = login(client, "alice@shopdemo.com")
    staff_h = login(client, "support@shopdemo.com", "Support@123")
    client.post("/api/refunds", headers=alice_h, json={"order_id": 3, "amount": 45000, "reason": "defective"})
    esc = client.get("/api/escalations", headers=staff_h).json()[0]
    r = client.post(f"/api/escalations/{esc['id']}/decision", headers=staff_h, json={"decision": "reject", "note": "Item was used"})
    assert r.status_code == 200
    db.expire_all()
    refund = db.query(Refund).one()
    assert refund.status == "rejected" and refund.rejection_reason == "Item was used"
    from app.models import EscalationDecision
    hist = db.query(EscalationDecision).all()
    assert len(hist) == 1 and hist[0].decision == "rejected" and hist[0].note == "Item was used"
    staff_id = db.query(User).filter_by(email="support@shopdemo.com").one().id
    assert db.query(AuditEvent).filter_by(
        event_type="refund_rejected", resource_type="refund", resource_id=refund.id, actor_id=staff_id,
    ).count() == 1
    from app.models import Ticket
    assert db.get(Ticket, refund.ticket_id).status == "resolved"


@pytest.mark.parametrize("note", [None, "   "])
def test_rejection_requires_a_nonblank_reason(client, db, note):
    from tests.conftest import login

    customer = login(client, "alice@shopdemo.com")
    staff = login(client, "support@shopdemo.com", "Support@123")
    created = client.post(
        "/api/refunds",
        headers=customer,
        json={"order_id": 3, "amount": 45000, "reason": "Needs review"},
    )
    escalation_id = client.get("/api/escalations", headers=staff).json()[0]["id"]
    body = {"decision": "reject"}
    if note is not None:
        body["note"] = note

    response = client.post(f"/api/escalations/{escalation_id}/decision", headers=staff, json=body)

    assert created.status_code == 202
    assert response.status_code == 422
    db.expire_all()
    assert db.query(Escalation).filter_by(id=escalation_id, decision="pending").count() == 1
    assert db.query(Refund).filter_by(status="pending_review").count() == 1
