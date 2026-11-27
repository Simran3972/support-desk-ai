# Support Desk Demo Script

Estimated recording time: 8-9 minutes. This is a script for the project owner to record or present; no demo video
has been recorded by this project.

## Before the demo

Use Python 3.12 or 3.13, Node.js 20/npm, Ollama with `qwen2.5:1.5b`, and a fresh disposable local database.
Before starting the backend, run `ollama pull qwen2.5:1.5b` and ensure Ollama is serving on port 11434. The example
uses a separate SQLite file so the seeded refund scenarios are not mixed with other local data. Choose a new
database filename for a repeat demo; the seed command does not reset an existing database.

In PowerShell from the repository root:

```powershell
Set-Location .\backend
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///./supportdesk-demo.db'
$env:SEED_DEMO_DATA = 'true'
$env:AI_PROVIDER = 'ollama'
$env:OLLAMA_BASE_URL = 'http://localhost:11434'
$env:OLLAMA_MODEL = 'qwen2.5:1.5b'
python -m alembic upgrade head
python -m app.seed
python -m app.ingest_policy
python -m app.ingest_policy --stats
python -m uvicorn app.main:app --reload
```

The first ingestion downloads the configured Sentence Transformers model if it is not cached and network access is
available. Confirm the collection has indexed chunks before demonstrating a policy answer. If ingestion or model
loading fails, the agent safely reports that policy context is unavailable; do not present retrieval as working.
Ollama requires no Mistral API key. Semantic policy retrieval still requires the Sentence Transformers model and
populated ChromaDB index.

In a second PowerShell terminal:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. API documentation is available at `http://localhost:8000/docs`. Use the seeded demo
accounts listed in [README.md](README.md); the seeded customer Alice has order `#1` (eligible) and order `#3`
(Rs 45,000, human review). Order `#1` is also `ORD-101`.

## Run of show

### 0:00-0:40 - Introduce the application

Show the customer portal and staff workspace. Explain that FastAPI owns authorization/refund decisions, the AI
agent uses four allowlisted tools, and payments are simulated. The demo uses the local Ollama model; it does not
make paid Mistral requests.

### 0:40-1:30 - Register and sign in

1. Select **Create your account** and register a new customer.
2. Show that registration creates a customer account, then use **Sign out**.
3. Sign in as the seeded Alice customer using the demo credentials in the README. Explain that the new account has
   no seeded orders; Alice is used for the order/refund scenarios.

### 1:30-2:05 - View orders

Open the customer dashboard and select **Recent orders**. Show the delivered eligible order `#1`, the expired
order `#2`, and high-value order `#3`. Open order `#1` to show item, category, delivery date and refund progress.

### 2:05-2:45 - Create a support ticket

Create a ticket with category **refund**, a short subject and description, and leave the related order unset.
Open the ticket and point out the saved customer/assistant messages, timestamps and status.

### 2:45-3:35 - Ask a policy question

In the ticket chat, ask: **"What is the return window for headphones?"**

Show that the response is based on indexed policy passages and includes the source/section. Explain that missing
or unavailable retrieval context produces a safe response instead of invented policy. The backend remains the
authority for actual refund eligibility.

### 3:35-4:20 - Ask about an order

Ask: **"Where is my order?"** The agent should request an order reference because this ticket has no linked order.
Reply: **"ORD-101"**. Show the order details response and the persisted clarification state.

### 4:20-5:10 - Request an eligible refund

Ask: **"Please refund order #1."** Show the simulated processed result and the updated refund progress. Explain
that the backend checks ownership, delivery, return window, remaining balance, idempotency and the policy rules;
the LLM does not approve the refund.

### 5:10-6:00 - Trigger human review

Create a second ticket and ask: **"Please refund order #3."** The full remaining amount exceeds Rs 5,000, so the
backend should create a pending-review refund and escalation without executing a payout.

### 6:00-7:25 - Review as support staff

Open the staff workspace in a separate/private browser window and sign in with the seeded support account. Open
**Escalations**, inspect the ticket/order context, then choose one decision:

- **Approve** to demonstrate the simulated payout and approved status; or
- **Reject** and enter a nonblank reason, which is required by the backend and staff UI.

Optionally add an internal note on the ticket and show that it is visible to staff, not the customer.

### 7:25-8:10 - Confirm the customer outcome

Return to Alice's customer session and refresh the ticket/order view. Show the updated refund status and the
system message reflecting the staff decision.

### 8:10-8:40 - Close with safeguards

Summarize that customer data is owner-scoped, refund decisions are backend-enforced, high-value cumulative refunds
require staff review, and payment integration is simulated. Do not describe the demo as a real payment or claim a
live Mistral request was made.

## Repeating the approval/rejection path

The seeded high-value order can only produce a fresh pending review before its refund is decided. To demonstrate
the other decision on a later run, initialize a new disposable SQLite filename, run the migrations and seed again,
then select the alternate staff decision. Do not try to approve and reject the same finalized escalation.
