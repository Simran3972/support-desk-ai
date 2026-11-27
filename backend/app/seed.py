"""Idempotent seed: python -m app.seed  (safe to run many times).

Run `alembic upgrade head` first: seeding does not create tables.
"""
import sys
from datetime import date, timedelta

from sqlalchemy.exc import OperationalError, ProgrammingError

from .db import SessionLocal
from .models import Order, User
from .security import hash_password


def seed(db=None):
    own = db is None
    db = db or SessionLocal()
    try:
        if db.query(User).count() == 0:
            t = date.today()
            users = [("Admin", "admin@shopdemo.com", "Admin@123", "admin"), ("Sam Support", "support@shopdemo.com", "Support@123", "staff"),
                     ("Alice Customer", "alice@shopdemo.com", "Password@123", "customer"), ("Bob Customer", "bob@shopdemo.com", "Password@123", "customer")]
            for n, e, p, r in users:
                db.add(User(name=n, email=e, password_hash=hash_password(p), role=r))
            db.flush()
            alice, bob = db.query(User).filter_by(email="alice@shopdemo.com").one(), db.query(User).filter_by(email="bob@shopdemo.com").one()
            d = lambda n: t - timedelta(days=n)
            orders = [  # (customer, status, delivered days ago, total, category, item)
                (alice, "delivered", 2, 2499, "electronics", "Bluetooth Headphones"),   # 1 eligible
                (alice, "delivered", 20, 1999, "electronics", "Phone Charger Kit"),      # 2 window expired
                (alice, "delivered", 3, 45000, "electronics", "Laptop 14 inch"),         # 3 above Rs 5,000 -> escalate
                (alice, "shipped", None, 1299, "clothing", "Running Shoes"),             # 4 not delivered
                (alice, "delivered", 5, 499, "books", "Python Crash Course"),            # 5 eligible
                (bob, "delivered", 1, 899, "clothing", "Cotton T-Shirt"),                # 6 Bob's order
            ]
            for i, (c, s, days, total, cat, item) in enumerate(orders):
                db.add(Order(order_number=f"ORD-{101 + i}", customer_id=c.id, status=s,
                             delivery_date=d(days) if days is not None else None,
                             total_amount=total, item_category=cat, item_name=item))
            db.commit()
    finally:
        if own:
            db.close()


if __name__ == "__main__":
    from .config import settings
    if not settings.should_seed_demo_data:  # demo accounts have published passwords: never in production
        print("Demo data seeding is disabled (SEED_DEMO_DATA=false or APP_ENV=production). Nothing seeded.")
        sys.exit(0)
    try:
        seed()
    except (OperationalError, ProgrammingError):
        print("Database tables are missing. Run `alembic upgrade head` first, then `python -m app.seed`.", file=sys.stderr)
        sys.exit(1)
    print("Seed complete.")
