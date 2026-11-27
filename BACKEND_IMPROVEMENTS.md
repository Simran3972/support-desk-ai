# Backend implementation notes

This file previously described an obsolete pre-Alembic design. Its old instructions about one active refund per
order, `Base.metadata.create_all()`, and manually applying partial-refund indexes do not apply to the current
project. Do not run the legacy SQL scripts.

## Current source of truth

- Database schema and supported migration workflow: [docs/MIGRATIONS.md](docs/MIGRATIONS.md) and
  [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md).
- Refund balances, partial refunds, idempotency, locking and approval decisions:
  [backend/app/services/refunds.py](backend/app/services/refunds.py).
- Current architecture and agent boundaries: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- Local setup and verification: [README.md](README.md).

The database schema is applied with Alembic. Multiple partial refunds per order are supported; the sum of live
refunds cannot exceed the order total. Refund balance calculations and human-review decisions are serialized by
the refund service. The one-active-refund SQL files in `backend/migrations/legacy/` are retained only as historical
reference and must not be executed.

Payments are simulated only. The SQLite and PostgreSQL concurrency behavior is covered by
`backend/tests/test_refund_concurrency.py` and `backend/tests/test_refund_concurrency_postgres.py`; PostgreSQL
tests require a disposable database configured through `PG_TEST_URL`.
