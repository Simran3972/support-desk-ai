"""Shared helpers for the refund concurrency tests (SQLite and PostgreSQL variants)."""
import threading
import uuid
from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import Escalation, Order, Refund
from app.services import refunds as svc
from app.models import User


def make_order(session, customer_id: int, total: float, category: str = "electronics") -> int:
    o = Order(order_number="ORD-T" + uuid.uuid4().hex[:10].upper(), customer_id=customer_id, status="delivered",
              delivery_date=date.today() - timedelta(days=1), total_amount=total, item_category=category,
              item_name="Concurrency test item")
    session.add(o)
    session.commit()
    return o.id


def live_total(session_factory, order_id: int) -> float:
    with session_factory() as s:
        v = s.execute(select(func.coalesce(func.sum(Refund.amount), 0))
                      .where(Refund.order_id == order_id, Refund.status.in_(svc.LIVE_STATUSES))).scalar()
        return round(float(v), 2)


def refund_rows(session_factory, order_id: int) -> int:
    with session_factory() as s:
        return s.execute(select(func.count(Refund.id)).where(Refund.order_id == order_id)).scalar()


def run_concurrent(session_factory, user_id: int, jobs: list[dict]) -> list[dict]:
    """Fire all jobs at the same moment, each with its OWN session (like separate requests)."""
    barrier = threading.Barrier(len(jobs))
    results: list = [None] * len(jobs)
    errors: list[str] = []

    def work(i: int, job: dict):
        s = session_factory()
        try:
            user = s.get(User, user_id)
            barrier.wait(timeout=30)
            results[i] = svc.request_refund(s, user, job["order_id"], job["amount"], "concurrency test",
                                            idempotency_key=job["key"])
        except Exception as e:  # surfaced below: a crash must fail the test, not hide
            errors.append(repr(e))
        finally:
            s.close()

    threads = [threading.Thread(target=work, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert not errors, errors
    assert all(r is not None for r in results), "a worker did not finish"
    return results


def run_concurrent_approvals(session_factory, staff_id: int, escalation_id: int) -> list[str | None]:
    """Approve one escalation from separate sessions, as simultaneous staff requests."""
    from app.models import User

    barrier = threading.Barrier(2)
    results: list[str | None] = [None, None]
    errors: list[str] = []

    def work(i: int):
        session = session_factory()
        try:
            staff = session.get(User, staff_id)
            escalation = session.get(Escalation, escalation_id)
            barrier.wait(timeout=30)
            results[i] = svc.decide_escalation(session, staff, escalation, "approve", "Concurrency test approval")
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            session.close()

    threads = [threading.Thread(target=work, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not errors, errors
    assert all(not thread.is_alive() for thread in threads), "an approval worker did not finish"
    return results
