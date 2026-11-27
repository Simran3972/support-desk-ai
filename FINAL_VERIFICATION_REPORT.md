# Final Verification Report

## Summary

The project's core assignment workflows are implemented, documented, and covered by the locally executable test
suite. The latest verification also exercised the running FastAPI APIs, Vite API proxy, and the real local
Sentence Transformers + Chroma integration. Live Mistral requests were attempted but did not produce a model
response; Docker and PostgreSQL concurrency remain unverified for the reasons below.

The original assignment PDF and [PHASE7_AUDIT.md](PHASE7_AUDIT.md) were reviewed. The requested
`ASSIGNMENT_COMPLIANCE.md` and `PHASE7_REPORT.md` files were not present in the repository.

## Files changed for final submission

- Updated: `README.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`.
- Created: `DEMO_SCRIPT.md`, `FINAL_VERIFICATION_REPORT.md`.
- No application source files or database migrations were changed in this final verification phase.

## Assignment compliance

| Area | Status | Evidence / qualification |
|---|---|---|
| Customer/staff authentication and access control | Implemented | Covered by backend auth and API tests; customer access is owner-scoped and staff actions are role-protected. |
| Tickets, conversation history and clarification state | Implemented | Persisted ticket messages and per-ticket conversation state are exercised by the backend tests. |
| Agent tools and policy retrieval | Implemented in code | Four allowlisted tools connect the agent to backend services and Chroma retrieval. Mock/provider and RAG tests are in the passing suite. |
| Refund eligibility and safety | Implemented | Backend services enforce ownership, inclusive return windows, remaining balance, partial refunds, idempotency, cumulative Rs 5,000 review and staff decisions. Payments are simulated. |
| Staff workflows | Implemented | Ticket filtering, staff notes/replies and escalation decisions are covered by API tests. |
| Frontend/backend integration | Verified | TypeScript and Vite production build pass; Vite `/api` proxy passed health and customer-login checks. No full browser walkthrough was performed. |
| Documentation and diagrams | Prepared | README, architecture diagram, ER diagram, demo script and this report are present. |
| Required demo video/walkthrough | Manual step remains | [DEMO_SCRIPT.md](DEMO_SCRIPT.md) prepares an 8-9 minute walkthrough. No video was recorded. |

## Verification results

| Check | Result |
|---|---|
| Full backend suite | **161 passed, 4 skipped, 1 warning** in 8.05 seconds. |
| Skips | Three PostgreSQL concurrency cases skipped because `PG_TEST_URL` is unset. The opt-in real embedding test skipped in the full-suite run because `RUN_RAG_INTEGRATION` was unset; it was then run explicitly and passed. |
| Warning | Starlette emits a deprecation warning for `anyio.abc.BlockingPortal`; it did not fail tests. |
| Migration tests | **3 passed, 1 warning**. Includes migration/model parity and migration lifecycle coverage. |
| Fresh SQLite migration and seed smoke test | Alembic upgrade succeeded in a disposable temporary DB; seed created **4 users and 6 orders** across admin, customer and staff roles. The temporary DB was removed. |
| Dependency check | `pip check`: **No broken requirements found.** |
| Python compilation | `compileall -q app tests`: passed. |
| Frontend TypeScript and production build | `npm run build` passed; `tsc` and Vite completed successfully (39 modules transformed). |
| Checked-in API schema | `docs/openapi.json` matches `app.openapi()`; both contain 13 paths. |
| Policy index state | Existing collection `return_policy` contains **7 chunks**. |
| Real RAG integration | `RUN_RAG_INTEGRATION=1 python -m pytest -q -rs tests/test_rag_integration.py`: **1 passed** using the cached real model and temporary Chroma collection. |
| Live retrieval | Real local embeddings returned `electronics` (0.434) and `Overview` (0.399) for the headphones return-window query. |
| Live Mistral | Provider and key load confirmed without exposing the key. Real SDK requests failed with HTTP 402 / provider code 2314 (error fields indicate a billing/credits/subscription restriction); a separate request encountered `ConnectError`. No model response was generated. |
| Live chat failure safety | Customer policy chat returned the safe provider-unavailable reply and created a support escalation; no refund was created and no MockProvider fallback occurred. |
| Live customer/staff APIs | Customer/staff login, owner-scoped order lists, ticket creation/messages, staff replies/internal notes, customer note denial, partial simulated refund, high-value escalation/rejection with reason, refund-list isolation, and unauthorized escalation-decision denial passed. |
| Vite API integration | `/api/health` and customer login through `http://localhost:5173` passed. |
| Docker | Not run: the Docker CLI is unavailable in this environment. |
| PostgreSQL concurrency | Not run: no `PG_TEST_URL` or `psql` CLI is configured. A localhost TCP listener responded, but a read-only PostgreSQL connection using ambient defaults was unavailable. The tests can downgrade the target schema, so no unknown database was used. |

The Python test environment was Python 3.13.0; the backend Dockerfile uses Python 3.12. The frontend environment was
Node.js 22.17.0 / npm 10.9.2. Current Mistral network checks resolve `api.mistral.ai`, reach TCP 443, and show no
configured HTTP(S) proxy; this does not remove the provider's HTTP 402 restriction.

The existing database was not reset or recreated. It initially had no users, so the idempotent development seed
added the documented 4 demo users and 6 orders. The live workflow checks then added two verification tickets,
processed a Rs 100 partial refund on Alice's order #1, escalated and rejected the full refund for order #3 with a
recorded reason, and created a human-support escalation after the live Mistral failure. These changes remain in
`backend/app.db`; no cleanup or refund reversal was performed. Read-only aggregate verification afterward showed:
4 users, 6 orders, 2 tickets, 9 messages, 2 refunds (1 processed, 1 rejected), 2 escalations (1 pending, 1
rejected), 1 escalation decision and 10 audit events.

## Configuration and cleanup review

- `backend/.env` is now present and ignored by the repository's `.env` / `.env.*` ignore patterns. The provider and
  key-loaded boolean were checked without printing the secret.
- The backend startup log confirms the Mistral provider/model and only a boolean key-configured state. It also
  warns that `JWT_SECRET_KEY` is unset and the development-only fallback is active. Set a unique local JWT secret
  and a separate strong production secret; production configuration rejects the development fallback.
- `.gitignore` excludes environment files, local databases, model/vector data, virtual environments, caches,
  `node_modules` and frontend build output.
- No TODO/FIXME/debugger/breakpoint markers were found in backend application or frontend source.
- No dependency upgrades or source-code changes were made as part of this final verification.
- An earlier npm installation reported four dependency advisories. They were not re-audited or force-fixed here;
  review them before a public deployment rather than applying unsafe upgrades blindly.

## Known limitations and remaining manual work

1. Live Mistral answers remain unverified. Resolve the provider HTTP 402 restriction (error code 2314; sanitized
   fields indicate billing/credits/subscription) with the Mistral account/API configuration, then retry. A separate
   `ConnectError` was observed, although DNS and TCP 443 later succeeded.
2. The real retrieval layer can return a borderline unrelated chunk (the electric-scooter warranty query scored
   0.304 against the electronics section at the 0.30 threshold). No retrieval architecture or threshold was
   changed during final verification.
3. Configure a confirmed disposable PostgreSQL test database through `PG_TEST_URL` before running the PostgreSQL
   concurrency tests. Those tests perform migration downgrade/setup operations on their target database.
4. Run Docker Compose on a machine with Docker Desktop and complete a browser-based customer/staff walkthrough.
5. Record the assignment's requested video or present the walkthrough using [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
6. Provision a real administrator before production use. Seeded demo accounts are for local demonstration only.
7. Payments are simulated; no real payment gateway or checkout is included.

## Windows PowerShell verification commands

Open PowerShell at the repository root and run backend checks:

```powershell
Set-Location .\backend
.\.venv\Scripts\Activate.ps1
python -m pytest -q -rs
python -m pip check
python -m compileall -q app tests
python -m pytest -q tests/test_migrations.py
```

In a new PowerShell opened at the repository root, run the frontend TypeScript check and production build (the
build script runs `tsc`):

```powershell
Set-Location .\frontend
npm run build
```

Optional real local-model test; it will skip if the configured model weights are not cached:

```powershell
Set-Location .\backend
$env:RUN_RAG_INTEGRATION = '1'
python -m pytest -q -rs tests/test_rag_integration.py
Remove-Item Env:RUN_RAG_INTEGRATION
```

Optional PostgreSQL concurrency test. Set `PG_TEST_URL` only to a disposable empty test database; these tests
perform destructive migration setup/downgrade on that database:

```powershell
Set-Location .\backend
$env:PG_TEST_URL = 'postgresql+psycopg2://USER:PASSWORD@localhost:5432/DISPOSABLE_TEST_DB'
python -m pytest -q -rs tests/test_refund_concurrency_postgres.py
Remove-Item Env:PG_TEST_URL
```

Docker verification, when Docker Desktop is available:

```powershell
Set-Location .
if (-not (Test-Path .env)) { Copy-Item .env.example .env } else { Write-Output '.env already exists; leaving it unchanged.' }
# Set a locally generated JWT_SECRET_KEY in .env; do not commit .env.
docker compose up --build
```
