"""Settings class (needs pydantic-settings). Builds Settings directly and ignores .env files."""
import pytest
from pydantic import ValidationError

from app.config import ConfigurationError, Settings, load_settings

GOOD_SECRET = "Xk3-9fQmT2vLw8RzYb4NcJ7dHs1UaE6pOgVn0KiMtBq_"
GOOD_DB = "postgresql+psycopg2://support:Zq8vN3mT7xLp2WcR@db:5432/supportdesk"
ENV_NAMES = ["APP_ENV", "DATABASE_URL", "JWT_SECRET_KEY", "JWT_SECRET", "JWT_ALGORITHM", "ACCESS_TOKEN_EXPIRE_MINUTES",
             "JWT_EXPIRE_MINUTES", "BCRYPT_ROUNDS", "CORS_ORIGINS", "LOG_LEVEL", "SEED_DEMO_DATA", "AI_PROVIDER",
             "MISTRAL_API_KEY", "MISTRAL_TIMEOUT_SECONDS", "SIMULATE_PAYMENT_FAILURE", "LLM_API_KEY",
             "OLLAMA_BASE_URL", "OLLAMA_MODEL", "OLLAMA_TIMEOUT_SECONDS",
             "EMBEDDING_MODEL", "EMBEDDING_CACHE_DIRECTORY", "CHROMA_PERSIST_DIRECTORY",
             "CHROMA_COLLECTION_NAME", "RAG_CHUNK_SIZE", "RAG_CHUNK_OVERLAP", "RAG_TOP_K",
             "RAG_RELEVANCE_THRESHOLD"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def make(**kw):
    return Settings(_env_file=None, **kw)


def prod(**kw):
    base = dict(app_env="production", database_url=GOOD_DB, jwt_secret_key=GOOD_SECRET, bcrypt_rounds=12,
                cors_origins="https://shop.example.org")
    base.update(kw)
    return make(**base)


def test_defaults_are_development_friendly():
    s = make()
    assert s.app_env == "development" and s.database_url.startswith("sqlite") and s.access_token_expire_minutes == 120
    assert s.jwt_signing_key and any("development secret" in w for w in s.startup_warnings)
    assert s.should_seed_demo_data is True and s.escalation_limit == 5000
    assert s.ai_provider == "ollama"
    assert s.ollama_base_url == "http://localhost:11434"
    assert s.ollama_model == "qwen2.5:1.5b"
    assert s.embedding_model == "sentence-transformers/all-MiniLM-L6-v2"
    assert s.rag_chunk_size == 600 and s.rag_chunk_overlap == 90 and s.rag_top_k == 3


def test_valid_production_settings_load():
    s = prod()
    assert s.is_production and s.should_seed_demo_data is False and s.jwt_signing_key == GOOD_SECRET


@pytest.mark.parametrize("override", [
    dict(jwt_secret_key=None), dict(jwt_secret_key="short"), dict(database_url="sqlite:///./app.db"),
    dict(cors_origins="*"), dict(bcrypt_rounds=4), dict(seed_demo_data=True), dict(simulate_payment_failure=True),
    dict(jwt_algorithm="none"), dict(ai_provider="mistral"),
])
def test_unsafe_production_settings_are_refused(override):
    with pytest.raises(ValidationError):
        prod(**override)


def test_environment_variables_and_legacy_names(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "legacy-name-secret-value-1234567890abcdef")
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "30")
    monkeypatch.setenv("CORS_ORIGINS", "http://a.com/, http://b.com")
    s = make()
    assert s.jwt_signing_key.startswith("legacy-name") and s.access_token_expire_minutes == 30
    assert s.cors_origin_list == ["http://a.com", "http://b.com"]
    monkeypatch.setenv("JWT_SECRET_KEY", "new-name-secret-value-1234567890abcdefgh")
    assert make().jwt_signing_key.startswith("new-name")


def test_blank_values_count_as_unset(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    monkeypatch.setenv("DATABASE_URL", "")
    s = make()
    assert s.mistral_api_key is None and s.database_url.startswith("sqlite")


def test_out_of_range_values_are_refused():
    for kw in (dict(access_token_expire_minutes=0), dict(access_token_expire_minutes=5000), dict(bcrypt_rounds=3),
               dict(bcrypt_rounds=40), dict(mistral_timeout_seconds=0), dict(mistral_timeout_seconds=121),
               dict(ollama_timeout_seconds=0), dict(ollama_timeout_seconds=601),
               dict(ollama_base_url="ftp://localhost:11434"),
               dict(ollama_base_url="http://user:pass@localhost:11434"),
               dict(rag_chunk_size=99), dict(rag_chunk_size=5001), dict(rag_chunk_overlap=1001),
               dict(rag_chunk_size=500, rag_chunk_overlap=500), dict(rag_top_k=0),
               dict(rag_top_k=21), dict(rag_relevance_threshold=-0.1), dict(rag_relevance_threshold=1.1),
               dict(app_env="staging"), dict(log_level="LOUD")):
        with pytest.raises(ValidationError):
            make(**kw)


def test_secrets_do_not_appear_in_repr_str_summary_or_errors():
    s = prod(llm_api_key="llm-key-value-123456", mistral_api_key="mistral-key-value-123456")
    shown = repr(s) + str(s) + repr(s.safe_summary())
    for secret in (GOOD_SECRET, "Zq8vN3mT7xLp2WcR", "llm-key-value-123456", "mistral-key-value-123456"):
        assert secret not in shown
    assert s.safe_summary()["jwt_secret_configured"] is True
    with pytest.raises(ValidationError) as exc:
        prod(jwt_secret_key="Zq8vN3mT7xLp2WcR-short", bcrypt_rounds=2)
    assert "Zq8vN3mT7xLp2WcR-short" not in str(exc.value)


def test_load_settings_raises_a_clean_configuration_error(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "super-secret-should-never-be-printed-123")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./app.db")
    with pytest.raises(ConfigurationError) as exc:
        load_settings()
    text = str(exc.value)
    assert "DATABASE_URL" in text and "super-secret-should-never-be-printed-123" not in text
    assert exc.value.__cause__ is None


def test_secret_values_lists_secrets_for_log_redaction():
    s = prod(mistral_api_key="mistral-key-value-123456")
    values = s.secret_values()
    assert GOOD_SECRET in values and "Zq8vN3mT7xLp2WcR" in values and "mistral-key-value-123456" in values
