# Configuration

All settings come from environment variables, optionally loaded from `.env` files. Source of truth: `backend/app/config.py`
(Pydantic Settings) and the pure rules in `backend/app/config_rules.py`.

Priority (highest first): real environment variables > `backend/.env` > `<project root>/.env` > built-in defaults.
Blank values count as "not set". Never commit a real `.env`; `.gitignore` allows only the two `*.example` files.

| Profile file | Use |
|---|---|
| `.env.example` | Development. Uses SQLite, Ollama AI, and demo data. Ollama must be installed separately. |
| `.env.production.example` | Production template. Every secret is blank and must be filled in. |

## Settings

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production`. Production turns on the checks below. |
| `DATABASE_URL` | `sqlite:///./app.db` | `sqlite://` or `postgresql[+driver]://`. Never printed (password is masked in summaries). |
| `JWT_SECRET_KEY` | none | Old name `JWT_SECRET` still works. Outside production a fixed development value is used with a warning. |
| `JWT_ALGORITHM` | `HS256` | Only `HS256`, `HS384`, `HS512`. `none` and asymmetric algorithms are refused. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `120` | 1-1440. Old name `JWT_EXPIRE_MINUTES` still works. There are no refresh tokens in this application. |
| `BCRYPT_ROUNDS` | `12` | 4-16. Tests use 4 for speed. |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Comma-separated `http(s)://host[:port]`. |
| `LOG_LEVEL` | `INFO` | Standard Python levels. |
| `SEED_DEMO_DATA` | on in dev/test, off in production | Controls `python -m app.seed`. |
| `SIMULATE_PAYMENT_FAILURE` | `false` | Test switch for the payment simulator. |
| `AI_PROVIDER` | `ollama` | `ollama` selects the local Ollama HTTP API; `mistral` selects the official Mistral SDK; `mock` is deterministic and intended for tests. Provider failures never fall back to another provider. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama API base URL. Direct backend runs use localhost; Docker Compose defaults to `http://host.docker.internal:11434`. |
| `OLLAMA_MODEL` | `qwen2.5:1.5b` | Local model used for intent planning and RAG-grounded policy answers. Pull it with `ollama pull qwen2.5:1.5b`. |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Request timeout, 1-600 seconds. |
| `MISTRAL_API_KEY` | none | Required when `AI_PROVIDER=mistral`; treated as a secret. |
| `MISTRAL_MODEL` | `mistral-small-latest` | Model used for structured intent classification and grounded policy answers. |
| `MISTRAL_TIMEOUT_SECONDS` | `20` | SDK request timeout, 1-120 seconds. |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Loaded lazily for explicit indexing or retrieval. The Hugging Face model cache avoids repeat downloads. |
| `EMBEDDING_CACHE_DIRECTORY` | `./data/models` | Local model-weight cache; Compose persists it in the `embedding_cache` volume. |
| `CHROMA_PERSIST_DIRECTORY` | `./data/chroma` | Persistent local ChromaDB storage; Compose persists it in the `chroma_data` volume. |
| `CHROMA_COLLECTION_NAME` | `return_policy` | Policy-only collection name. |
| `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP` | `600` / `90` | Character-based, heading-aware chunking limits. Overlap must be smaller than chunk size. |
| `RAG_TOP_K` | `3` | Maximum candidate policy chunks for a retrieval query (1-20). |
| `RAG_RELEVANCE_THRESHOLD` | `0.30` | Minimum cosine similarity (0-1); initial value to tune against real policy queries. |

The Rs 5,000 escalation limit is a business rule and is deliberately not an environment setting.

## Production checks (the application refuses to start if any fail)

- `JWT_SECRET_KEY` present, at least 32 characters, not a placeholder or the development value, not low-variety.
- `DATABASE_URL` is PostgreSQL with a non-weak password (SQLite is refused).
- `CORS_ORIGINS` has no `*`. A localhost origin only produces a warning.
- `BCRYPT_ROUNDS` at least 12; `SIMULATE_PAYMENT_FAILURE` and `SEED_DEMO_DATA` are false.
- `MISTRAL_API_KEY` present when `AI_PROVIDER=mistral`.

Checks that apply everywhere: JWT algorithm allow-list, database URL scheme, CORS origin format, numeric and RAG
settings ranges, collection name format, Ollama URL/timeout validity, and a Mistral key when
`AI_PROVIDER=mistral`. Ollama requires no API key.
A failure raises `ConfigurationError` listing the problems by setting name. It never prints the values.
Warnings (such as the development secret) are logged once at startup.

## How secrets are protected

- Secrets are `SecretStr`; `repr`/`str` of the settings object print a masked summary (`safe_summary()`).
- Validation errors name settings, not values; the original pydantic error is suppressed in `ConfigurationError`.
- A log filter replaces any configured secret that reaches a log line with `***` (`logging_conf.RedactingFilter`).
- The startup log records only yes/no for secrets.
- No API endpoint returns settings.

## Policy index and model cache

The policy index is built explicitly with `python -m app.ingest_policy` from `backend`; `--stats` reports the
collection state without loading the embedding model. The API does not ingest policy or load the model at startup.
Sentence Transformer model weights are cached under `EMBEDDING_CACHE_DIRECTORY`; Chroma files are stored under
`CHROMA_PERSIST_DIRECTORY`. Both paths are ignored by Git. Docker Compose uses named volumes for persistence.

## Generate a secret

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Production notes

- Seeding is skipped in production, so a new production database has **no users**. A command to create the first
  admin account is a follow-up item for the authentication work.
- `docker-compose.yml` requires `JWT_SECRET_KEY` (compose stops if it is empty) and defaults `APP_ENV` to `development`.
  For a real deployment set `APP_ENV=production` and `POSTGRES_PASSWORD` in `.env`.
