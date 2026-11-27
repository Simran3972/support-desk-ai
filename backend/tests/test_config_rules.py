"""Pure configuration rules (no database, no Pydantic). Plain asserts."""
from app.config_rules import (DEV_JWT_SECRET, check_settings, db_password, mask_url, normalize_origins)

GOOD_SECRET = "Xk3-9fQmT2vLw8RzYb4NcJ7dHs1UaE6pOgVn0KiMtBq_"
GOOD_DB = "postgresql+psycopg2://support:Zq8vN3mT7xLp2WcR@db:5432/supportdesk"


def prod(**over):
    kw = dict(app_env="production", database_url=GOOD_DB, jwt_secret=GOOD_SECRET, jwt_algorithm="HS256",
              bcrypt_rounds=12, cors_origins=["https://shop.example.org"], ai_provider="mock")
    kw.update(over)
    return check_settings(**kw)


def dev(**over):
    kw = dict(app_env="development", database_url="sqlite:///./app.db", jwt_secret=None, jwt_algorithm="HS256",
              bcrypt_rounds=12, cors_origins=["http://localhost:5173"])
    kw.update(over)
    return check_settings(**kw)


def test_valid_production_config_has_no_errors():
    errors, _ = prod()
    assert errors == []


def test_production_requires_a_strong_jwt_secret():
    assert any("JWT_SECRET_KEY is required" in e for e in prod(jwt_secret=None)[0])
    assert any("at least 32" in e for e in prod(jwt_secret="short-but-random-Xk3")[0])
    for bad in (DEV_JWT_SECRET, "replace_with_a_long_random_string_please_x", "change-me-in-your-env-file-ok-1234567",
                "replace_with_output_of_secrets_token_urlsafe_48"):
        assert any("placeholder" in e for e in prod(jwt_secret=bad)[0]), bad
    assert any("variety" in e for e in prod(jwt_secret="a" * 40)[0])


def test_jwt_algorithm_allow_list():
    for alg in ("none", "NONE", "RS256", "", "hs256"):
        assert any("JWT_ALGORITHM" in e for e in dev(jwt_algorithm=alg)[0]), alg
    for alg in ("HS256", "HS384", "HS512"):
        assert dev(jwt_algorithm=alg)[0] == []


def test_production_rejects_sqlite_and_weak_database_passwords():
    assert any("PostgreSQL" in e for e in prod(database_url="sqlite:///./app.db")[0])
    for url in ("postgresql://u:support_password@db/x", "postgresql://u:postgres@db/x", "postgresql://u:replace_me@db/x",
                "postgresql://u@db/x"):
        assert any("password" in e for e in prod(database_url=url)[0]), url
    assert any("DATABASE_URL" in e for e in prod(database_url="mysql://u:p@db/x")[0])


def test_production_cors_rules():
    assert any("'*'" in e for e in prod(cors_origins=["*"])[0])
    assert any("CORS_ORIGINS entries" in e for e in prod(cors_origins=["https://shop.example.org/path"])[0])
    assert any("CORS_ORIGINS entries" in e for e in prod(cors_origins=["shop.example.org"])[0])
    errors, warnings = prod(cors_origins=["http://localhost:3000"])
    assert errors == [] and any("localhost" in w for w in warnings)
    assert prod(cors_origins=[])[0] == []  # same-origin deployment behind a proxy


def test_production_other_guards():
    assert any("BCRYPT_ROUNDS" in e for e in prod(bcrypt_rounds=4)[0])
    assert any("SIMULATE_PAYMENT_FAILURE" in e for e in prod(simulate_payment_failure=True)[0])
    assert any("SEED_DEMO_DATA" in e for e in prod(seed_demo_data=True)[0])
    assert any("MISTRAL_API_KEY" in e for e in prod(ai_provider="mistral", mistral_api_key=None)[0])
    assert prod(ai_provider="mistral", mistral_api_key="k" * 20)[0] == []
    assert any("mock" in w for w in prod(ai_provider="mock")[1])


def test_development_is_permissive_but_warns():
    errors, warnings = dev()
    assert errors == [] and any("development secret" in w for w in warnings)
    errors, warnings = dev(jwt_secret="short")
    assert errors == [] and any("shorter than 32" in w for w in warnings)
    assert dev(bcrypt_rounds=4)[0] == [] and dev(cors_origins=["*"])[0] == []
    assert any("MISTRAL_API_KEY" in e for e in dev(ai_provider="mistral")[0])
    assert dev(ai_provider="mistral", mistral_api_key="test-key")[0] == []
    assert dev(ai_provider="ollama")[0] == []


def test_rag_configuration_is_validated_without_rejecting_defaults():
    assert dev()[0] == []
    assert any("EMBEDDING_MODEL" in e for e in dev(embedding_model=" ")[0])
    assert any("EMBEDDING_CACHE_DIRECTORY" in e for e in dev(embedding_cache_directory=" ")[0])
    assert any("CHROMA_COLLECTION_NAME" in e for e in dev(chroma_collection_name="x")[0])
    assert any("CHROMA_COLLECTION_NAME" in e for e in dev(chroma_collection_name="127.0.0.1")[0])
    assert any("RAG_CHUNK_OVERLAP" in e for e in dev(rag_chunk_size=100, rag_chunk_overlap=100)[0])
    assert any("RAG_TOP_K" in e for e in dev(rag_top_k=0)[0])
    assert any("RAG_RELEVANCE_THRESHOLD" in e for e in dev(rag_relevance_threshold=float("nan"))[0])


def test_messages_never_contain_secret_values():
    secret, pw = "SuperSecretValue-98765-abcdefXYZ", "TopSecretDbPw123"
    errors, warnings = check_settings(app_env="production", database_url=f"postgresql://u:{pw}@db/x", jwt_secret=secret,
                                      jwt_algorithm="none", bcrypt_rounds=4, cors_origins=["*"])
    text = " ".join(errors + warnings)
    assert errors and secret not in text and pw not in text


def test_normalize_origins():
    assert normalize_origins(" http://a.com/ , http://b.com,,http://a.com ") == ["http://a.com", "http://b.com"]
    assert normalize_origins("") == []


def test_mask_url_hides_password_only():
    assert mask_url("postgresql://u:pw123@db:5432/x") == "postgresql://u:***@db:5432/x"
    assert mask_url("sqlite:///./app.db") == "sqlite:///./app.db"
    assert db_password("postgresql://u:pw123@db/x") == "pw123" and db_password("sqlite:///a.db") is None
