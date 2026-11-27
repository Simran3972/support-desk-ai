# Policy RAG architecture

## What RAG does here

Retrieval-Augmented Generation (RAG) first finds passages from the indexed return policy, then makes those passages
available to the selected language provider. The support agent now uses semantic retrieval for policy questions.
Retrieved text is explanatory context, not an eligibility decision or authorization to issue a refund. The refund
service and PostgreSQL remain authoritative.

## Components

- **Sentence Transformers** runs the local `sentence-transformers/all-MiniLM-L6-v2` model. Its 384-dimensional
  embeddings represent policy chunks and natural-language queries in the same vector space. Model loading is
  lazy and cached for the process; model weights are cached on disk.
- **ChromaDB** stores policy text, vectors, stable IDs and section/source metadata in a persistent local
  collection. Cosine distance is used; customer, payment and transaction data are not indexed.
- **The document processor** reads `backend/app/policy/return_policy.md`, keeps section headings in chunk text
  and metadata, and splits long sections near sentence/word boundaries.
- **The retriever** returns a structured `RetrievalResult`, including source, section, chunk index and similarity.
  If the collection is missing/empty or all candidates are below threshold, it returns an explicit
  `no_relevant_context` result instead of treating the nearest vector as relevant.
- **The CLI** performs ingestion and reports collection stats. API startup does not download the model or rebuild
  the index.

```mermaid
flowchart LR
  MD[return_policy.md] --> CLI[Explicit ingestion command]
  CLI --> LOAD[Load sections and metadata]
  LOAD --> CHUNK[Sentence-aware chunks<br/>600 chars / 90 overlap]
  CHUNK --> EMB[Sentence Transformers<br/>all-MiniLM-L6-v2]
  EMB --> DB[(Persistent ChromaDB<br/>cosine distance)]
  QUERY[Natural-language query] --> EMB
  EMB --> SEARCH[Top-k vector search]
  DB --> SEARCH
  SEARCH --> GATE[Similarity threshold]
  GATE -->|Relevant| OUT[Structured policy chunks<br/>source + section]
  GATE -->|No match| NONE[Explicit no-context result]
```

The ingestion pipeline remains explicit and independent of API startup. The agent integration is shown in
[the overall architecture](./ARCHITECTURE.md).

## Ingestion and chunking

Run ingestion from the backend directory:

```powershell
Set-Location 'backend'
python -m app.ingest_policy
python -m app.ingest_policy --stats
```

The first ingestion downloads the configured embedding model if it is not already cached and network access is
available. Subsequent runs reuse the local cache. Ingestion is explicit; it does not happen at API startup or per
query. The retriever only loads cached weights (`local_files_only`); if the model is missing, it reports an
embedding error instead of attempting a download from a customer request. The default CLI run can be repeated
after editing the Markdown file. It upserts deterministic chunk IDs
and removes stale IDs for that source, so changed policy text replaces the previous indexed version rather than
leaving duplicate or obsolete passages. An empty/unreadable document fails without deleting the current index.

Chunks retain `source`, `section_title`, `chunk_index`, `content_hash` and `document_hash`. Headings are included
in the embedded text as well as metadata. Default chunk size is 600 characters and overlap is 90 characters;
paragraph/sentence boundaries are preferred, with word-boundary splitting for unusually long statements.
Configure these values with `RAG_CHUNK_SIZE` and `RAG_CHUNK_OVERLAP`.

## Embeddings, search and relevance

The embedder generates normalized 384-dimensional vectors for document chunks and queries. The vector store
records the embedding model and dimension in collection metadata and raises a clear error if a non-empty
collection is queried or written with an incompatible model/dimension. Changing the embedding model requires
using a new collection name and re-ingesting; do not mix vectors from different models.

Chroma returns cosine **distance**. The retriever computes similarity as `1 - distance`, requests at most
`RAG_TOP_K` candidates, then discards scores below `RAG_RELEVANCE_THRESHOLD`. The defaults (`3` and `0.30`) are
initial tuning values, not a guarantee of relevance. A missing collection, empty collection, empty query or
below-threshold results all produce an explicit no-context result with a reason. Vector-store and embedding
failures raise typed errors rather than being presented as successful empty retrieval.

The agent calls `PolicyRetriever` for policy questions and passes only relevant chunks to the selected provider.
No-context results skip generation; vector-store or embedding failures produce a safe unavailable response rather
than falling back to keyword search. The backend's existing keyword policy service remains available to the refund
rules as an internal eligibility input. RAG never approves, calculates or executes a refund.

## Agent integration and safety

The planner returns a constrained intent. Order references and any explicit refund amount are parsed from the
customer's current message, not generated by the model. The agent dispatches only the existing
`get_order_details`, `search_return_policy`, `process_refund` and `escalate_to_human` Python tools; model output
cannot name arbitrary tools or execute code. In mock mode, policy answers quote retrieved text. With Ollama or
Mistral selected, a separate structured-answer request receives the retrieved passages and is instructed to answer
only from them. Source and section labels appended to the response come from retriever metadata, never
model-generated citation text.

Order references in `ORD-...` format are looked up against the database's exact `order_number`; numeric references
continue to support the existing internal order-ID workflow. Refund amounts are parsed from the customer's message,
not taken from planner output. The refund service independently checks customer ownership, delivery, inclusive
return-window boundaries, category eligibility, remaining balance, idempotency and the cumulative Rs 5,000 review
threshold. Only staff-authorized routes can approve an escalation.

`ConversationState` is stored per ticket and customer. It records the current intent, resolved internal order ID,
missing information and step to support clarification turns. It is not an authorization source: order ownership
and business eligibility are rechecked through backend tools when an operation is requested. The existing
ticket-ownership check prevents another customer from reading or updating that state; no schema change is needed.

## Persistence and configuration

| Setting | Default | Purpose |
|---|---|---|
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Local embedding model |
| `EMBEDDING_CACHE_DIRECTORY` | `./data/models` | Downloaded model cache |
| `CHROMA_PERSIST_DIRECTORY` | `./data/chroma` | Chroma persistent database |
| `CHROMA_COLLECTION_NAME` | `return_policy` | Policy collection |
| `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP` | `600` / `90` | Chunking controls |
| `RAG_TOP_K` | `3` | Candidate count |
| `RAG_RELEVANCE_THRESHOLD` | `0.30` | Minimum cosine similarity |

The local `backend/data/` directory is ignored by Git. Docker Compose mounts persistent `chroma_data` and
`embedding_cache` named volumes at `/srv/data/chroma` and `/srv/data/models`. Keep those volumes when rebuilding
containers if you want to retain the policy index and avoid downloading model weights again.

## Updating the policy index

1. Edit `backend/app/policy/return_policy.md`.
2. From `backend`, run `python -m app.ingest_policy`.
3. Check `python -m app.ingest_policy --stats` for the collection count.

With Docker Compose, use:

```powershell
docker compose exec backend python -m app.ingest_policy
docker compose exec backend python -m app.ingest_policy --stats
```

Policy content is the only indexed source in this phase. Do not send customer records, passwords, payment details,
messages or transactional data to the policy collection.

## Tests

Offline unit tests use deterministic embedding fakes, a mock provider and temporary Chroma collections; they do
not call Mistral or need an API key:

```powershell
Set-Location 'backend'
python -m pytest -q tests/test_policy_documents.py tests/test_embeddings.py tests/test_vector_store.py tests/test_policy_retriever.py tests/test_agent_rag.py tests/test_mistral_provider.py
python -m pytest -q
```

The end-to-end integration test uses the real local embedding model and a temporary Chroma directory. It is
skipped by default and requires the model to be cached under `EMBEDDING_CACHE_DIRECTORY`:

```powershell
$env:RUN_RAG_INTEGRATION = '1'
python -m pytest -q tests/test_rag_integration.py
```

If the model is not cached, the integration test reports a skip rather than claiming the real-model path passed.
