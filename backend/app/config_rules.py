"""Pure (standard-library only) configuration rules.

Kept separate from app/config.py so the rules can be unit-tested without Pydantic or a database.
Messages name settings, never their values: error text must be safe to print and log.
"""
import ipaddress
import math
import re
from urllib.parse import urlsplit, urlunsplit

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-not-for-production"
ALLOWED_JWT_ALGORITHMS = ("HS256", "HS384", "HS512")  # symmetric only; "none" and asymmetric algorithms are refused
MIN_PROD_JWT_SECRET_LENGTH = 32
MIN_PROD_DISTINCT_CHARS = 8
MIN_PROD_BCRYPT_ROUNDS = 12
PLACEHOLDER_MARKERS = ("change", "replace", "placeholder", "example", "your_", "your-", "dev-only",
                       "insecure", "default", "password", "secret_key", "123456")
WEAK_DB_PASSWORDS = {"support_password", "password", "postgres", "admin", "root", "secret", "1234", "12345678"}
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0")


def normalize_origins(raw: str) -> list[str]:
    """'a, b/ ,a' -> ['a', 'b']  (trimmed, no trailing slash, de-duplicated, order kept)."""
    seen: list[str] = []
    for part in (raw or "").split(","):
        item = part.strip().rstrip("/")
        if item and item not in seen:
            seen.append(item)
    return seen


def db_password(url: str) -> str | None:
    try:
        return urlsplit(url).password
    except ValueError:
        return None


def mask_url(url: str) -> str:
    """postgresql://user:pw@host:5432/db -> postgresql://user:***@host:5432/db"""
    try:
        parts = urlsplit(url)
        if parts.password is None:
            return url
        port = f":{parts.port}" if parts.port else ""
        netloc = f"{parts.username or ''}:***@{parts.hostname or ''}{port}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return "<unparseable database url>"


def _looks_like_placeholder(value: str) -> bool:
    low = value.lower()
    return any(m in low for m in PLACEHOLDER_MARKERS)


def check_settings(*, app_env: str, database_url: str, jwt_secret: str | None, jwt_algorithm: str,
                   bcrypt_rounds: int, cors_origins: list[str], ai_provider: str = "mock",
                   mistral_api_key: str | None = None, simulate_payment_failure: bool = False,
                   seed_demo_data: bool = False, embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2",
                   embedding_cache_directory: str = "./data/models", chroma_persist_directory: str = "./data/chroma",
                   chroma_collection_name: str = "return_policy", rag_chunk_size: int = 600,
                   rag_chunk_overlap: int = 90, rag_top_k: int = 3,
                   rag_relevance_threshold: float = 0.30) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings). Any error must stop the application from starting."""
    errors: list[str] = []
    warnings: list[str] = []
    prod = app_env == "production"

    # --- rules for every environment -------------------------------------------------------------
    if jwt_algorithm not in ALLOWED_JWT_ALGORITHMS:
        errors.append(f"JWT_ALGORITHM must be one of {', '.join(ALLOWED_JWT_ALGORITHMS)}")
    scheme = urlsplit(database_url).scheme.split("+")[0] if database_url else ""
    if scheme not in ("sqlite", "postgresql"):
        errors.append("DATABASE_URL must be a sqlite:// or postgresql:// URL")
    if ai_provider == "mistral" and not mistral_api_key:
        errors.append("MISTRAL_API_KEY is required when AI_PROVIDER=mistral")
    if not embedding_model.strip():
        errors.append("EMBEDDING_MODEL must not be empty")
    if not embedding_cache_directory.strip():
        errors.append("EMBEDDING_CACHE_DIRECTORY must not be empty")
    if not chroma_persist_directory.strip():
        errors.append("CHROMA_PERSIST_DIRECTORY must not be empty")
    collection_is_ip = False
    try:
        ipaddress.ip_address(chroma_collection_name)
        collection_is_ip = True
    except (ValueError, TypeError):
        pass
    if (len(chroma_collection_name) < 3 or len(chroma_collection_name) > 512 or collection_is_ip
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]", chroma_collection_name)
            or ".." in chroma_collection_name):
        errors.append("CHROMA_COLLECTION_NAME must be 3-512 characters, start and end with a letter or number, and contain only letters, numbers, '.', '_' or '-'")
    if not 100 <= rag_chunk_size <= 5000:
        errors.append("RAG_CHUNK_SIZE must be between 100 and 5000")
    if not 0 <= rag_chunk_overlap <= 1000 or rag_chunk_overlap >= rag_chunk_size:
        errors.append("RAG_CHUNK_OVERLAP must be between 0 and 1000 and smaller than RAG_CHUNK_SIZE")
    if not 1 <= rag_top_k <= 20:
        errors.append("RAG_TOP_K must be between 1 and 20")
    if not math.isfinite(rag_relevance_threshold) or not 0 <= rag_relevance_threshold <= 1:
        errors.append("RAG_RELEVANCE_THRESHOLD must be between 0 and 1")
    for origin in cors_origins:
        if origin != "*" and not _ORIGIN_RE.match(origin):
            errors.append("CORS_ORIGINS entries must look like https://host[:port] (no path, no trailing slash)")
            break

    # --- production only ---------------------------------------------------------------------------
    if prod:
        if not jwt_secret:
            errors.append("JWT_SECRET_KEY is required in production")
        else:
            if len(jwt_secret) < MIN_PROD_JWT_SECRET_LENGTH:
                errors.append(f"JWT_SECRET_KEY must be at least {MIN_PROD_JWT_SECRET_LENGTH} characters in production")
            if _looks_like_placeholder(jwt_secret) or jwt_secret == DEV_JWT_SECRET:
                errors.append("JWT_SECRET_KEY looks like a placeholder or development value; generate a random one")
            if len(set(jwt_secret)) < MIN_PROD_DISTINCT_CHARS:
                errors.append("JWT_SECRET_KEY has too little variety to be a random secret")
        if scheme == "sqlite":
            errors.append("DATABASE_URL must point to PostgreSQL in production, not SQLite")
        elif scheme == "postgresql":
            pw = db_password(database_url)
            if not pw:
                errors.append("DATABASE_URL must include a database password in production")
            elif pw.lower() in WEAK_DB_PASSWORDS or _looks_like_placeholder(pw):
                errors.append("DATABASE_URL uses a weak or placeholder database password")
        if "*" in cors_origins:
            errors.append("CORS_ORIGINS must not contain '*' in production")
        if any(any(h in o for h in _LOCAL_HOSTS) for o in cors_origins):
            warnings.append("CORS_ORIGINS contains a localhost origin in production")
        if bcrypt_rounds < MIN_PROD_BCRYPT_ROUNDS:
            errors.append(f"BCRYPT_ROUNDS must be at least {MIN_PROD_BCRYPT_ROUNDS} in production")
        if simulate_payment_failure:
            errors.append("SIMULATE_PAYMENT_FAILURE must be false in production")
        if seed_demo_data:
            errors.append("SEED_DEMO_DATA must be false in production (demo accounts use published passwords)")
        if ai_provider == "mock":
            warnings.append("AI_PROVIDER=mock in production: replies are not produced by a real LLM")
    else:
        if not jwt_secret:
            warnings.append("JWT_SECRET_KEY not set: using the built-in development secret (never do this in production)")
        elif len(jwt_secret) < MIN_PROD_JWT_SECRET_LENGTH:
            warnings.append("JWT_SECRET_KEY is shorter than 32 characters (production will refuse this)")
    return errors, warnings
