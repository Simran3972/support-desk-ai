# Database schema

Owned by Alembic: `backend/migrations/versions/0001_initial_schema.py`. SQLite for local development,
PostgreSQL for Docker. Tests build the schema from the same migrations.

```mermaid
erDiagram
  USERS ||--o{ ORDERS : places
  USERS ||--o{ TICKETS : opens
  ORDERS o|--o{ TICKETS : "linked (optional)"
  TICKETS ||--o{ MESSAGES : has
  ORDERS ||--o{ REFUNDS : "has many (partial refunds)"
  TICKETS o|--o{ REFUNDS : "linked (optional)"
  TICKETS ||--o{ ESCALATIONS : has
  REFUNDS o|--o{ ESCALATIONS : "reviewed via (optional)"
  ESCALATIONS ||--o{ ESCALATION_DECISIONS : "decision history"
  TICKETS ||--o| CONVERSATION_STATES : "agent state"
  USERS ||--o{ REFUNDS : requests
  USERS o|--o{ REFUNDS : reviews
  USERS o|--o{ ESCALATIONS : assigned
  USERS ||--o{ ESCALATION_DECISIONS : decides
  USERS ||--o{ CONVERSATION_STATES : owns
  ORDERS o|--o{ CONVERSATION_STATES : references
  USERS o|--o{ AUDIT_EVENTS : acts

  USERS { int id PK
    string name
    string email UK
    string password_hash
    string role "customer|staff|admin"
    datetime created_at
    datetime updated_at }
  ORDERS { int id PK
    string order_number UK "ORD-101"
    int customer_id FK
    string status "placed|shipped|delivered|cancelled"
    date delivery_date
    numeric total_amount
    string item_category
    string item_name
    datetime created_at }
  TICKETS { int id PK
    int customer_id FK
    int order_id FK "nullable"
    string subject
    text description
    string category
    string status
    string priority
    datetime created_at
    datetime updated_at }
  MESSAGES { int id PK
    int ticket_id FK
    string sender_type "customer|agent(AI)|staff|system|internal_note"
    text content
    datetime created_at }
  REFUNDS { int id PK
    int order_id FK
    int ticket_id FK "nullable"
    numeric amount
    text reason
    string status "pending_review|processed|approved|rejected"
    int requested_by FK
    int reviewed_by FK "nullable"
    string idempotency_key UK
    string payment_ref
    text rejection_reason
    datetime created_at
    datetime updated_at }
  ESCALATIONS { int id PK
    int ticket_id FK
    int refund_id FK "nullable"
    text summary
    string priority
    int assigned_to FK "nullable"
    string decision "pending|approved|rejected|more_info"
    text internal_note
    datetime created_at
    datetime updated_at }
  ESCALATION_DECISIONS { int id PK
    int escalation_id FK
    int decided_by FK
    string decision
    text note
    datetime created_at }
  CONVERSATION_STATES { int id PK
    int ticket_id FK_UK
    int customer_id FK
    int order_id FK "nullable"
    string intent
    json missing_information
    string current_step
    datetime updated_at }
  AUDIT_EVENTS { int id PK
    int actor_id FK "nullable"
    string event_type
    string resource_type
    int resource_id
    json metadata
    datetime created_at }
```

Notes
- Money is `NUMERIC(12,2)`. The ORM reads it as `float` today; all comparisons round to 2 decimals.
- `messages.sender_type = 'agent'` is the **AI assistant**, not a staff member. Staff users have `role = 'staff'`.
- Foreign keys use the default `RESTRICT` behaviour: nothing is cascade-deleted. SQLite enforces foreign keys
  because `app/db.py` sets `PRAGMA foreign_keys=ON` on every connection.
- `CHECK` constraints restrict `role`, order/ticket/refund/escalation statuses, priorities, message sender types,
  `refunds.amount > 0` and `orders.total_amount >= 0`.
- `conversation_states` and `escalation_decisions` exist from Phase 1. Decision history is written by the
  escalation decision service. The agent uses `conversation_states` for per-ticket clarification state.

## Refund concurrency and partial refunds

Rules: several refunds per order are allowed. The sum of **live** refunds (`pending_review`, `processed`,
`approved`) must never exceed `orders.total_amount`. Rejected refunds do not count.

A database constraint cannot express "sum of other rows <= total", so the guarantee is built from four layers
in `app/services/refunds.py`:

1. **Lock the order, then calculate.** The order is locked inside the transaction before the balance is read.
   The balance comes from `SUM(refunds.amount)` in the database, never from client or LLM input.
   If a customer omits the amount, the service uses this locked balance as the full-refund amount; a supplied
   amount is only a partial-refund request and must not exceed the same balance.
2. **Idempotency, twice.** The key is checked before locking (fast path) and again after the lock is held
   (a concurrent request with the same key may have just committed). `refunds.idempotency_key` is also `UNIQUE`,
   so a missed check cannot create a second row; an `IntegrityError` is turned into a "duplicate" result.
3. **Atomic payout step.** The refund row is flushed (unique key enforced) before the simulated payout. If the
   payout fails, the whole transaction rolls back, so no refund row exists for a payout that did not happen.
4. **Serialize staff decisions.** An escalation is locked and refreshed before approval or rejection. Its refund
   row is also locked on PostgreSQL; SQLite serializes the writer. Only the transaction that still sees a pending
   refund can call the payment simulator and record the decision.

An unverified or inaccessible order on a refund request creates a ticket-bound escalation without creating a
refund record. The customer receives the same safe response whether the order is absent or belongs to someone else.
Staff rejection requires a nonblank reason, stored on both the refund and the append-only escalation decision.
Approval and rejection are audited against the refund as well as the escalation; audit metadata contains IDs, not
the customer's reason or other unnecessary personal information.

| | PostgreSQL | SQLite |
|---|---|---|
| Lock | `SELECT ... FOR UPDATE` on the single `orders` row. Other orders are not blocked. | No row locks. A no-op `UPDATE orders SET id = id WHERE id = :id` takes the database-wide write lock. Writers wait up to 30 s (busy timeout), WAL mode lets readers continue. |
| Staff decision | Lock and refresh the escalation and associated refund rows before payout. | A no-op update on the escalation takes the write lock; reloading it after the lock serializes decisions. |
| Effect | Concurrent requests for the same order run one after another; each sees the previous commit. | All writers are serialised, not only those for the same order. Fine for local development, not for production. |
| Failure mode | Lock wait, then normal commit. | If the 30 s timeout is exceeded the request returns an `error` outcome ("No refund was made"); it never over-refunds. |

Confirmed business rules
- Return window is inclusive: delivered N days ago is eligible when N <= window days.
- The Rs 5,000 human-review limit applies to the **cumulative** live refunds of an order including the new request
  (otherwise a large refund could be split into small pieces to avoid review). This is the confirmed business rule.
- Held lock during the simulated payout is acceptable only because the payout is a local simulation.
  A real gateway would need provider-side idempotency and an outbox, not a database lock held across a network call.

Verification results and the exact environment limitations are recorded in
[`../FINAL_VERIFICATION_REPORT.md`](../FINAL_VERIFICATION_REPORT.md). Relevant tests include
`tests/test_partial_refunds.py`, `tests/test_refund_concurrency.py` (SQLite),
`tests/test_refund_concurrency_postgres.py` (needs a disposable `PG_TEST_URL`), and `tests/test_migrations.py`.
