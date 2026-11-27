# Architecture

```mermaid
flowchart LR
  subgraph Browser
    C[Customer UI<br/>React + TypeScript]
    S[Support dashboard<br/>React + TypeScript]
  end
  C & S -->|REST + JWT| API[FastAPI backend<br/>routers + services]
  API --> DB[(Relational database<br/>SQLite local / PostgreSQL deployment)]
  API --> AG[AI support agent]
  AG --> LLM[Intent planner and policy answerer<br/>Ollama, Mistral SDK or MockProvider]
  AG --> T1[get_order_details]
  AG --> T2[search_return_policy<br/>semantic Chroma retrieval]
  AG --> T3[process_refund]
  AG --> T4[escalate_to_human]
  T2 --> RET[PolicyRetriever]
  RET --> EMB[Sentence Transformers<br/>cached local model]
  EMB --> VDB[(Persistent ChromaDB)]
  T1 & T3 & T4 --> RULES[Refund rules service<br/>ownership, delivery, window,<br/>amount, duplicates, cumulative Rs 5,000 review]
  T3 --> PAY[Simulated payment service]
  RULES --> DB
  RULES -->|cumulative live refunds exceed Rs 5,000| ESC[Escalation record]
  ESC --> S
  S -->|approve / reject / more info| RULES
```

## Policy retrieval and agent integration

```mermaid
flowchart LR
  MD[return_policy.md] --> CLI[Explicit ingestion CLI]
  CLI --> PARSE[Heading-aware chunking<br/>stable IDs + content hashes]
  PARSE --> EMBED[Sentence Transformers<br/>all-MiniLM-L6-v2]
  EMBED --> VDB[(Persistent ChromaDB<br/>cosine similarity)]
  Q[Policy question] --> RET[Policy retriever<br/>top-k + relevance threshold]
  RET --> EMBED
  RET --> VDB
  VDB --> RET
  RET -->|Relevant passages + metadata| LLM[Ollama or Mistral grounded answer<br/>or extractive mock answer]
  RET -->|No context / unavailable| SAFE[Explicit safe response]
```

The agent passes only retrieved passages to the policy-answer call. It attaches source and section labels from
retriever metadata rather than accepting model-generated citations. Missing or below-threshold context does not
reach the answer model; retrieval failures do not silently fall back to keyword search. The existing keyword policy
service remains available to the backend refund rules as an internal eligibility input.

## End-to-end conversation

```mermaid
sequenceDiagram
  actor Customer
  participant API as FastAPI chat route
  participant Agent as Support agent
  participant LLM as Ollama, Mistral or MockProvider
  participant RAG as PolicyRetriever
  participant Chroma as ChromaDB
  participant Tools as Allowlisted backend tools
  participant Rules as Refund rules service
  participant DB as Relational database

  Customer->>API: Send ticket message
  API->>API: Check ticket ownership; save customer message
  API->>Agent: Process current message and persisted conversation state
  Agent->>LLM: Classify current-message intent
  LLM-->>Agent: Validated intent only
  Agent->>Agent: Parse order reference and explicit amount from customer text
  alt Policy question
    Agent->>RAG: Search natural-language question
    RAG->>Chroma: Query top-k vectors
    Chroma-->>RAG: Matches, scores, source and section metadata
    RAG-->>Agent: Relevant passages or explicit no-context result
    alt Relevant passages
      Agent->>LLM: Generate answer from retrieved passages only
      LLM-->>Agent: Structured answer text
      Agent->>Agent: Append source labels from retrieved metadata
    else No context or retrieval unavailable
      Agent->>Agent: Return safe no-context response
    end
  else Order, refund, or human request
    Agent->>Tools: Call one allowlisted Python tool
    Tools->>Rules: Recheck ownership and transactional rules
    Rules->>DB: Read/write orders, refunds, escalations
    DB-->>Rules: Persisted result
    Rules-->>Tools: Authoritative outcome
    Tools-->>Agent: Tool result
  end
  Agent->>DB: Persist per-ticket ConversationState and reply
  Agent-->>API: Reply based on retrieved context or confirmed tool result
  API-->>Customer: Return assistant message
```

Conversation state is keyed by ticket and customer. It records intent, resolved order ID, missing fields and the
current step. A stored order ID is only a conversation hint: ownership and eligibility are rechecked through backend
tools for every operation. The chat route already enforces ticket ownership, and no schema migration is required.

## Key idea: the LLM suggests, the backend decides
1. The planner returns only a constrained intent. Order references and explicit refund amounts are parsed from the
   customer's message rather than accepted from model output.
2. The agent invokes only the existing allowlisted Python tools; it does not execute model-supplied SQL, Python,
   shell commands or arbitrary tool names.
3. Refund services independently enforce ownership, inclusive return windows, refundable balance, partial refunds,
   idempotency and the cumulative Rs 5,000 review threshold. Only staff-authorized routes approve escalations.
4. Policy answers use retrieved context and real source metadata. Recognized prompt-injection phrases and unsupported
   staff approval claims are blocked and audited; backend checks remain authoritative if an instruction is not detected.

## Human review flow
When cumulative live refunds including the request exceed Rs 5,000 -> refund saved as `pending_review` +
escalation (`pending`) + ticket `escalated`
-> staff opens Escalation review -> Approve (simulated payout, refund `approved`), Reject, or Request more info
-> a system message is added to the customer's chat -> audit event saved.
