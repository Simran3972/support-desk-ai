# Phase 7 Audit: Assignment Completeness

Audit date: 2026-11-27

## Scope and status key

Compared the original assignment PDF with the current backend, frontend, tests, migrations, seed data, deployment
files and documentation. The repository root is `support-desk`; implementation paths below are relative to it.

- **Complete**: implemented and supported by code or test evidence.
- **Partial**: core behavior exists but a stated checklist item, edge case, or presentation detail is missing.
- **Missing**: not found in the repository or current implementation.

## Executive summary

The core assignment workflows are present: customer/staff authentication and authorization, isolated customer data,
ticket chat and persisted clarification state, the four allowlisted agent tools, policy retrieval, backend-owned
refund validation, idempotency, human review, staff decisions, migrations, seed accounts/orders, responsive screens,
and consistent API error envelopes. The current backend suite passes.

The main actionable findings are:

1. Ticket filtering supports status, priority and text search, but not category. This is explicitly requested in the
   Phase 7 audit checklist; the original PDF only names general search/filter, priority and status.
2. The customer dashboard counts open tickets correctly but renders all tickets in the "Open tickets" panel.
3. Input constraints are applied before the `clean()` validator strips whitespace, so whitespace-only names,
   subjects, descriptions, messages, or refund reasons can normalize to empty values after passing minimum length.
4. `BACKEND_IMPROVEMENTS.md` is stale and contradicts the current migration and refund design.
5. The assignment's demo-video/live-walkthrough deliverable is not present in the repository. This is an external
   submission item rather than an application-code gap.

## Requirement-by-requirement audit

| Assignment requirement | Current implementation and evidence | Status | Recommended action |
|---|---|---|---|
| Customer registration, sign-in and logout | [auth.py](backend/app/routers/auth.py) provides registration/login and [security.py](backend/app/security.py) issues expiring JWTs. [auth.tsx](frontend/src/pages/auth.tsx) provides both screens; [App.tsx](frontend/src/App.tsx) logout clears the browser token and user state. There is intentionally no server-side token-revocation endpoint. | Complete | No change required for the assignment's client logout journey. Server-side revocation would be an optional enhancement. |
| Role-based authorization | [security.py](backend/app/security.py) reloads the user and role from the database; staff/admin routes use `staff_user`. Registration fixes new accounts to `customer`. `test_role_claim_in_token_is_ignored_authorization_uses_database_role` and `test_register_cannot_choose_role` in [test_auth_config.py](backend/tests/test_auth_config.py) and [test_api.py](backend/tests/test_api.py) verify this. | Complete | No change required. |
| Customers access only their own orders, tickets, messages and refunds | [orders.py](backend/app/routers/orders.py), [tickets.py](backend/app/routers/tickets.py), and [refunds.py](backend/app/routers/refunds.py) apply owner checks or owner-scoped queries; inaccessible resources return 404. Customer ticket detail omits internal notes and staff-only escalations. `test_customer_cannot_access_other_customers_data`, `test_customer_refund_list_contains_only_the_customers_own_refunds`, and `test_another_customer_cannot_read_or_change_conversation_state` cover isolation. | Complete | No change required. |
| Ticket creation, history and status | [tickets.py](backend/app/routers/tickets.py) creates the ticket and initial messages, persists customer/agent/staff/system messages, rejects customer replies to closed tickets, and lets staff update status/priority. [customer.tsx](frontend/src/pages/customer.tsx) renders chat history, timestamps, status and refund progress. `test_ticket_creation_and_conversation_saved` covers persistence and owner access. | Complete | No change required. |
| Agent multi-turn clarification | [agent.py](backend/app/agent/agent.py) stores intent, order ID, missing fields and step in `ConversationState`; a later order reference resumes the pending intent. Ownership and eligibility are rechecked before action. `test_missing_order_id_asks_and_no_refund`, `test_multi_turn_order_id_answer`, and state-isolation tests in [test_agent_rag.py](backend/tests/test_agent_rag.py) provide evidence. | Complete | No change required. |
| Required agent tools | [tools.py](backend/app/agent/tools.py) implements `get_order_details`, `search_return_policy`, `process_refund`, and `escalate_to_human`. The agent dispatches these Python functions; model output is constrained to an intent, and order references/amounts are parsed from the current customer message. | Complete | No duplicate tools or agent framework needed. |
| Refund eligibility, partial refunds and idempotency | [refunds.py](backend/app/services/refunds.py) is authoritative for ownership, delivered status, category policy, inclusive return window, remaining balance, partial refunds, idempotency and simulated payout. It serializes balance calculations under an order lock. Tests include `test_multiple_partial_refunds_never_exceed_order_total`, `test_return_window_is_inclusive`, and `test_duplicate_submission_creates_one_refund` in [test_partial_refunds.py](backend/tests/test_partial_refunds.py) and [test_api.py](backend/tests/test_api.py). | Complete | No change required. |
| Refunds above Rs 5,000 require human review | [refunds.py](backend/app/services/refunds.py) applies the limit to cumulative live refunds and creates a pending escalation. [test_splitting_a_large_refund_cannot_bypass_human_review](backend/tests/test_partial_refunds.py) and [test_refund_above_5000_escalates_and_is_not_executed](backend/tests/test_api.py) cover it. | Complete | No change required. |
| Invalid/inaccessible refund orders escalate safely | The refund service creates a ticket-bound escalation without creating a refund and returns the same non-disclosing response for absent and foreign orders. Tests: `test_invalid_or_inaccessible_refund_order_escalates_without_disclosure` in [test_api.py](backend/tests/test_api.py), plus agent cases in [test_agent_rag.py](backend/tests/test_agent_rag.py). | Complete | No change required. |
| Staff ticket management and escalation decisions | [tickets.py](backend/app/routers/tickets.py) exposes staff list/detail, reply, status/priority updates and internal notes; [refunds.py](backend/app/routers/refunds.py) restricts escalation review/decisions to staff/admin. The frontend implements these flows in [staff.tsx](frontend/src/pages/staff.tsx). More-info updates the ticket to `waiting_customer`; staff replies/notes are persisted. Tests cover staff access, notes, rejection reasons, failures and concurrent approvals. | Complete | No change required. |
| Staff ticket filtering/search by status, priority and category | The API list in [tickets.py](backend/app/routers/tickets.py) accepts status, priority and subject/description text query. [staff.tsx](frontend/src/pages/staff.tsx) exposes those three controls. Neither layer accepts or displays a category filter. The PDF asks for general search/filter, priority and status; the Phase 7 checklist additionally calls out category. | Partial | Add a validated category query parameter, staff selector and focused API/UI-contract tests to satisfy the Phase 7 checklist; note that category is not explicit in the PDF. |
| Consistent API validation and error responses | [schemas.py](backend/app/schemas.py) uses Pydantic constraints; [errors.py](backend/app/errors.py) standardizes application, HTTP, validation and unexpected-error envelopes. API tests verify 401/403/404/409/422/502 behavior and safe failure messages. However, `clean()` runs after minimum-length validation and strips whitespace, allowing normalized empty fields for some inputs. Ticket list filter values are also plain strings rather than constrained enums. | Partial | Validate normalized values after cleanup and add tests for whitespace-only inputs. Constrain status/priority/category query values if those filters are exposed. |
| Database relationships, constraints, indexes and migrations | [models.py](backend/app/models.py) defines entities, foreign keys, checks and indexes; [0001_initial_schema.py](backend/migrations/versions/0001_initial_schema.py) owns the schema. `test_fresh_upgrade_creates_every_table_and_matches_models` and `test_downgrade_to_base_then_upgrade_again` in [test_migrations.py](backend/tests/test_migrations.py) verify migration parity and reversibility. | Complete | No migration needed for the current implementation. A category index can be considered if category filtering is added and data volume warrants it. |
| Frontend integration and responsive customer/staff journeys | React pages call the existing `/api` endpoints through [api.ts](frontend/src/api.ts); [nginx.conf](frontend/nginx.conf) proxies `/api/` to FastAPI. Screens are responsive via [styles.css](frontend/src/styles.css). TypeScript and production build pass. In [customer.tsx](frontend/src/pages/customer.tsx), the "Open tickets" count filters resolved/closed tickets, but the list renders the unfiltered ticket array. | Partial | Filter the displayed dashboard list to the same open-ticket set used for its count. |
| Loading, empty, validation and error states | [ui.tsx](frontend/src/ui.tsx) provides shared loading, empty and error components. Dashboard sections, ticket detail, staff list/detail, and forms use these states. The order selector in `NewTicket` starts an orders request but does not render its loading or error state. | Partial | Surface the optional-order request's loading/error state; keep ticket creation usable when no order is selected. |
| Seed data and realistic demo scenarios | [seed.py](backend/app/seed.py) safely seeds demo customer/staff/admin users and six representative orders (eligible, expired, high-value, not delivered, and another customer's order). [README.md](README.md) documents accounts and the demo journey. Tests use Alembic migrations and seed data in [conftest.py](backend/tests/conftest.py). | Complete | Pre-seeded tickets/refunds are not required; the documented workflow creates them. |
| OpenAPI/API documentation | FastAPI exposes Swagger/OpenAPI. The checked-in [openapi.json](docs/openapi.json) has 13 paths, matching the runtime app's 13 paths in this audit. | Complete | Regenerate the export if routes change. |
| Architecture, schema and local setup documentation | [README.md](README.md), [ARCHITECTURE.md](docs/ARCHITECTURE.md), [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md), [MIGRATIONS.md](docs/MIGRATIONS.md), [CONFIGURATION.md](docs/CONFIGURATION.md), and [RAG_ARCHITECTURE.md](docs/RAG_ARCHITECTURE.md) describe setup, stack, data model, retrieval and refund safety. [BACKEND_IMPROVEMENTS.md](BACKEND_IMPROVEMENTS.md) is an obsolete conflicting document: it claims one active refund per order, instructs running legacy partial-index SQL, says the app uses `create_all()`, and says escalation locking/Alembic are not implemented. Those claims contradict the current code and [MIGRATIONS.md](docs/MIGRATIONS.md). | Partial | Update or remove the obsolete document so it cannot direct operators to conflict with current migrations/business rules. |
| Local deployment and technology requirements | [docker-compose.yml](docker-compose.yml), [backend/Dockerfile](backend/Dockerfile), [frontend/Dockerfile](frontend/Dockerfile), `.env.example`, and `.env.production.example` provided PostgreSQL/SQLite setup, persistent Chroma/model volumes, mock-default AI configuration and placeholders at audit time. Ollama subsequently became the local default. Docker was not run during this audit. | Complete (files); runtime unverified | Run Compose separately in a Docker-enabled environment before claiming container integration. |
| Automated tests and integration scenarios | Backend tests cover auth/access, ticket conversation, missing order, eligible/expired/high-value/duplicate refunds, injection, payment/database errors, migrations and agent/RAG. Current suite result is below. No frontend/browser test runner is configured in [package.json](frontend/package.json); the assignment's required integration journeys are covered with FastAPI TestClient tests. | Complete for required backend/integration coverage | Browser-level end-to-end coverage is optional improvement, not a blocker established by the PDF. |
| Demo video or live walkthrough deliverable | No demo video or walkthrough artifact was found in the repository inventory. The assignment lists this as a submission deliverable. | Missing (submission artifact) | Record a 5–10 minute walkthrough or arrange a live walkthrough outside the application code changes. |

## Genuine gaps versus optional improvements

### Assignment/checklist gaps to address if Phase 7 implementation is approved

- Add category filtering to satisfy the explicit Phase 7 checklist; the original PDF only names general search/filter, priority and status.
- Correct the customer dashboard so the "Open tickets" panel only lists open/in-progress/waiting/escalated tickets, consistent with its count.
- Revalidate text after whitespace/control-character cleanup so normalized blank values cannot pass.
- Fix or retire `BACKEND_IMPROVEMENTS.md`; its current operational instructions conflict with the actual Alembic schema and partial-refund design.
- Complete the external demo-video/live-walkthrough deliverable before assignment submission.

### Lower-priority UX/operational improvements

- Show loading/error feedback while the ticket form loads the optional order list.
- Consider constraining invalid ticket-list filter values and adding a category index only if query volume justifies it.
- Consider a documented first-admin bootstrap procedure for a newly deployed production database. Local evaluation is covered by seeded demo accounts; production deployment is optional in the assignment.
- Add browser-level UI tests if desired. Current frontend has no test script, but required workflow tests exist at the API integration layer.

## Pre-change audit verification

- Backend: `pytest -q -rs --tb=no --show-capture=no` — **155 passed, 4 skipped, 1 warning**.
- Skipped: three PostgreSQL concurrency tests because `PG_TEST_URL` is unset; one real Sentence Transformers/Chroma integration test because the configured `all-MiniLM-L6-v2` model cache is absent.
- `pip check` — passed.
- `compileall -q app tests` — passed.
- Frontend `tsc --noEmit` — passed.
- Vite production build to a temporary directory — passed.
- Runtime OpenAPI path check — checked-in and runtime exports both contain 13 paths; no path differences.
- Docker Compose was not executed. At this audit-only stage, no application source files were changed.

## Post-audit implementation record

The table above records the repository state before implementation. After the user approved proceeding, these
actionable findings were addressed:

- Added validated category filtering to the staff ticket list API and UI. Status and priority filters now use
  constrained values, and the text query is capped at 100 characters. Regenerated the checked-in
  [openapi.json](docs/openapi.json) from the runtime API.
- Moved required-text cleanup to Pydantic's before-validation stage, preserving non-string values for normal type
  validation. Whitespace-only required strings now return the standard 422 envelope instead of being accepted or
  raising a raw validator exception.
- Made the customer dashboard render the same open-ticket subset that it counts.
- Added loading, empty and error feedback for the optional order selector on the ticket form.
- Replaced the obsolete [BACKEND_IMPROVEMENTS.md](BACKEND_IMPROVEMENTS.md) instructions with current migration,
  partial-refund and concurrency references.
- No migration or dependency change was needed.

Final verification after these changes:

- Backend full suite: **161 passed, 4 skipped, 1 warning**.
- Focused API/refund tests: **42 passed, 1 warning**.
- `pip check`, `compileall -q app tests`, frontend `tsc --noEmit`, and Vite production build: passed.
- Runtime and checked-in OpenAPI path sets match; `GET /api/tickets` documents the category filter.
- Three PostgreSQL concurrency tests were skipped because `PG_TEST_URL` is unset; the real embedding integration
  test was skipped because model weights are not in the configured cache. Docker was not run.

The demo video/live walkthrough remains an external submission item and was not produced as part of this code
change. Browser-level UI tests are also not present; frontend verification here is the TypeScript check and
production build.
