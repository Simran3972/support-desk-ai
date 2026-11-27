# Live Mistral + RAG Verification Report

This is a historical record of Mistral verification before the Ollama provider was added. The default provider
described below reflected the configuration at that time; the current local-development default is Ollama.

## Result

**The live integration is configured, but a successful live Mistral response has not been verified.** On
2026-11-27, `backend/.env` loaded successfully: the selected provider was `mistral`, the key-loaded check was
true, and the configured model was `mistral-small-latest`. No key value was printed or logged by the verification.

Real requests were attempted through the existing SDK/provider and agent, but failed before a model response was
returned. Repeated direct SDK calls returned HTTP **402**, provider code **2314**. A local classifier examined the
provider's error fields without printing their text and found wording indicating a billing/credits/subscription
restriction. The exact wording/body is not reproduced. A separate policy-answer/full-agent attempt encountered
`ConnectError`. DNS resolution and TCP 443 to `api.mistral.ai` succeeded on a later check, with no configured
HTTP(S) proxy; this is consistent with an intermittent/path-specific connection failure, but its exact cause is
unconfirmed. There is no live generated answer or source-attributed answer to report.

The API key was checked only as a boolean and was never displayed or logged.

Follow-up verification sent all three requested customer questions through the actual ticket-message API:
`What is your return policy?`, `Where is my order #1?`, and `Can I get a refund for order #3?`. All three requests
returned the safe provider-unavailable message. The refund count remained unchanged at two; no order lookup or
refund decision ran because Mistral planning failed first. These checks created customer tickets 6–8 and their
provider-failure escalations in the development database.

The configured official SDK is `mistralai==3.9.0`; it posts to
`https://api.mistral.ai/v1/chat/completions`, uses the SDK's HTTP Bearer `Authorization` scheme, and receives the
configured 20-second timeout with retries disabled. The key is non-empty and loaded as a `SecretStr`; its value
was not displayed or logged. DNS and a direct TCP connection to port 443 succeeded. A separate direct
policy-answer call used three locally retrieved Chroma passages and confirmed they were serialized into the SDK
request, but the API returned HTTP **402** before generating an answer. The normal customer policy turn did not
reach retrieval because its earlier planning call failed.

## Configuration and implementation inspected

- [backend/app/config.py](backend/app/config.py): at the time of this Mistral verification, `AI_PROVIDER` defaulted to `mock`; Mistral was selected explicitly
  with `AI_PROVIDER=mistral`; the configured model defaults to `mistral-small-latest`; `MISTRAL_API_KEY` is a
  `SecretStr`, and configuration validation requires it when Mistral is selected.
- [backend/app/agent/llm.py](backend/app/agent/llm.py): `get_provider()` returns `MockProvider` only when the
  configured provider is `mock`. With `mistral`, it creates the official SDK adapter using the configured key,
  model and timeout. It does not catch a provider failure and switch to mock. HTTP status codes are now logged
  without response-body text, separating HTTP failures such as 402 from connection exception types.
- [backend/app/agent/agent.py](backend/app/agent/agent.py): a policy intent enters `_policy_reply()`, which calls
  the existing retrieval tool. If retrieval has no relevant context, the agent returns its safe no-context
  response without asking the policy-answer provider. With context, it passes retrieved chunks to
  `llm_policy_answer()`.
- [backend/app/agent/tools.py](backend/app/agent/tools.py): `search_return_policy()` calls the existing
  `PolicyRetriever`; no second pipeline was added.
- [backend/app/services/policy_retriever.py](backend/app/services/policy_retriever.py): the configured local
  Sentence Transformers model embeds the query and ChromaDB searches the existing persistent collection.

Source inspection confirms that the relevant chunks and their source/section metadata are serialized into the
Mistral policy-answer request. During the live attempt, instrumentation at the existing provider call boundary
observed two retrieved passages, both from `return_policy.md` (`electronics` and `Overview`), with text present.
The SDK call then failed with `ConnectError`; the context was constructed and handed to the provider, but there
was no successful server-side completion to confirm acceptance or generation. The answer system prompt restricts
answers to supplied passages. The agent appends source labels from retriever metadata and does not accept
model-generated citations.

Provider errors are converted to `ProviderError`; the agent returns an unavailable message and attempts human
escalation. The live failed agent turn returned the safe unavailable message, created one escalation in an
in-memory verification database, created no refunds, and recorded zero calls to either `MockProvider` method.
The full API workflow also confirmed that a customer policy chat gets the safe provider-unavailable reply while
the app is configured for Mistral. This confirms no silent mock fallback on the observed provider failure.

## Real retrieval checks

The existing collection remained populated:

```text
Collection: return_policy
Exists: yes
Stored chunks: 7
```

Real local embeddings and the existing retriever produced these results:

| Query | Retrieval result |
|---|---|
| `What is the return window for headphones?` | `relevant`; `electronics` similarity 0.434 and `Overview` 0.399, source `return_policy.md`. |
| `What is today's weather forecast for Paris?` | `no_relevant_context`, reason `below_relevance_threshold`, 0 chunks. |
| `What is the warranty term for an electric scooter?` | `no_relevant_context`, reason `below_relevance_threshold`, 0 chunks. |
| `What warranty applies to an electric scooter?` | `relevant`; `electronics` similarity 0.304, just above the 0.30 threshold. This is a borderline false positive: the chunk does not establish an electric-scooter warranty. |
| `What is the return window for headphones?` (agent policy-answer attempt) | Retriever returned 2 relevant passages: `electronics` and `Overview`. Both passage texts and metadata were observed at the Mistral provider-call boundary; that request failed with `ConnectError`, so no live response was produced. |

Only the final row entered the agent's policy-answer path; the other query checks were retriever-only.

One retrieval limitation was observed: `Does the store's pet insurance cover veterinary bills?` returned the
`grocery` chunk at similarity 0.323, just above the configured 0.30 threshold, although that chunk does not answer
the question. Likewise, an interplanetary-spacecraft return-policy query retrieved generic policy sections.
Therefore the threshold alone does not establish that retrieved text supports every specific question. The Mistral
grounding prompt is intended to refuse unsupported answers, but that behavior could not be verified live here.

## Live workflow checklist

| Requested verification | Status |
|---|---|
| Confirm Mistral selected instead of mock | **Verified:** `MistralProvider`, configured provider `mistral`. |
| Confirm key loaded without revealing it | **Verified:** boolean check true; secret never printed. |
| Run a policy question through the agent using Mistral | **Attempted:** the actual chat API returned the safe unavailable response on provider failure. A direct agent policy-answer attempt retrieved context but the provider request failed with `ConnectError`. |
| Confirm retrieved chunks reached a live Mistral request | **Partially verified:** both passage texts and metadata were observed in the payload at the provider-call boundary; remote acceptance could not be confirmed because the request failed. |
| Verify a live Mistral response and source attribution | **Not verified:** no generated response was returned. |
| Exercise unrelated/no-context cases through the live agent | **Not completed:** real retrieval was tested independently; no live Mistral agent completion succeeded. |
| Verify provider errors do not fall back to mock | **Verified on a failed live turn:** safe unavailable reply, no MockProvider calls, no refund, and escalation recorded. |
| Follow-up API smoke questions | **Attempted:** all 3 requested questions returned the safe fallback; no refund was created. |
| Direct Mistral policy-answer call with retrieved context | **Attempted:** 3 retrieved passages were present in the SDK payload; API returned HTTP 402, so no answer was generated. |

## Commands executed

From `backend`, the provider/key probe printed only provider, model name and key-loaded status; it did not print
secret values. Its result was:

```powershell
& '.\.venv\Scripts\python.exe' -c "from app.config import settings; print('provider:', settings.ai_provider); print('model:', settings.mistral_model); print('Mistral key loaded:', bool(settings.mistral_api_key and settings.mistral_api_key.get_secret_value()))"
```

```text
provider: mistral
model: mistral-small-latest
Mistral key loaded: True
```

The collection check was:

```powershell
& '.\.venv\Scripts\python.exe' -m app.ingest_policy --stats
```

The real retrieval checks used `get_policy_retriever().retrieve(...)` for the tabled queries and the unsupported
pet-insurance query. For the live agent attempt, the existing provider's `complete` call was instrumented to record
only passage count, source/section labels and whether text was present; it then called the real SDK. The failed
turn returned:

```text
Our AI assistant is temporarily unavailable. No automated action was taken. Your message has been saved and sent to a support agent.
mock_fallback_calls: 0
temporary_db_refunds: 0
temporary_db_escalations: 1
```

The direct SDK status diagnostic reported HTTP `402`. A later call produced `ConnectError`. Error bodies and all
credentials were withheld. A safe scan of the structured error fields found billing/credits/subscription-related
wording and provider code `2314`; the exact provider explanation remains undisclosed. The result is not inferred
from the status alone.

The subsequent network probe resolved `api.mistral.ai` and connected to TCP 443; HTTP proxy variables were absent.
The earlier `ConnectError` therefore remains intermittent or request-path-specific, not a confirmed general DNS or
TCP outage.

## Next steps to complete successful live verification

`backend/.env` is now present and ignored by the repository's `.env` / `.env.*` ignore patterns. Do not copy its
key into chat or reports. First resolve the account/API billing or credits restriction associated with HTTP 402 and investigate the
intermittent `ConnectError` (the response body was intentionally not logged). Then retry a short provider request. After it succeeds, exercise
the grounded policy answer and unrelated/no-context behavior through the chat endpoint, confirming the actual
Mistral response and source labels before claiming full live verification.

Safe configuration check:

```powershell
Set-Location .\backend
& '.\.venv\Scripts\python.exe' -c "from app.config import settings; print('provider:', settings.ai_provider); print('key loaded:', bool(settings.mistral_api_key and settings.mistral_api_key.get_secret_value())); print('model:', settings.mistral_model)"
```

