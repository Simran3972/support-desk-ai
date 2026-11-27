"""Centralised, validated configuration (environment variables and optional .env files).

Priority: real environment variables > backend/.env > ../.env > defaults.
Production settings are validated at import time: the application refuses to start on an unsafe configuration.
Secrets are SecretStr or kept out of repr/summary; nothing here is ever returned by an API endpoint.
"""
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, PrivateAttr, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .config_rules import DEV_JWT_SECRET, check_settings, db_password, mask_url, normalize_origins


class ConfigurationError(Exception):
    """Raised at startup when settings are missing or unsafe. The message lists problems, never values."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Invalid configuration:\n  - " + "\n  - ".join(problems))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore",
        case_sensitive=False, env_ignore_empty=True, populate_by_name=True)

    # --- application ---------------------------------------------------------------------------
    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"  # comma-separated

    # --- database --------------------------------------------------------------------------------
    database_url: str = Field("sqlite:///./app.db", repr=False)  # may contain a password: never printed

    # --- authentication -------------------------------------------------------------------------
    jwt_secret_key: SecretStr | None = Field(None, validation_alias=AliasChoices("JWT_SECRET_KEY", "JWT_SECRET"))
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(
        120, ge=1, le=1440, validation_alias=AliasChoices("ACCESS_TOKEN_EXPIRE_MINUTES", "JWT_EXPIRE_MINUTES"))
    bcrypt_rounds: int = Field(12, ge=4, le=16)  # cost factor; production requires >= 12

    # --- demo / test switches ------------------------------------------------------------------
    seed_demo_data: bool | None = None  # None = on in development/test, off in production
    simulate_payment_failure: bool = False

    # --- AI planner ------------------------------------------------------------------------------
    ai_provider: Literal["ollama", "mistral", "mock"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:1.5b"
    ollama_timeout_seconds: int = Field(120, ge=1, le=600)
    llm_api_key: SecretStr = SecretStr("")  # retained only for redaction of legacy deployments
    mistral_api_key: SecretStr | None = None
    mistral_model: str = "mistral-small-latest"
    mistral_timeout_seconds: int = Field(20, ge=1, le=120)

    # --- policy retrieval ------------------------------------------------------------------------
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_cache_directory: str = "./data/models"
    chroma_persist_directory: str = "./data/chroma"
    chroma_collection_name: str = "return_policy"
    rag_chunk_size: int = Field(600, ge=100, le=5000)
    rag_chunk_overlap: int = Field(90, ge=0, le=1000)
    rag_top_k: int = Field(3, ge=1, le=20)
    rag_relevance_threshold: float = Field(0.30, ge=0.0, le=1.0)

    _warnings: list[str] = PrivateAttr(default_factory=list)

    @field_validator("app_env", mode="before")
    @classmethod
    def _lower_env(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_level(cls, v):
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("ollama_base_url")
    @classmethod
    def _valid_ollama_base_url(cls, value):
        try:
            parts = urlsplit(value.strip())
            parts.port
        except ValueError:
            raise ValueError("OLLAMA_BASE_URL must be a valid HTTP(S) URL without credentials") from None
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment):
            raise ValueError("OLLAMA_BASE_URL must be a valid HTTP(S) URL without credentials")
        return value.strip().rstrip("/")

    @model_validator(mode="after")
    def _validate_environment(self):
        errors, warnings = check_settings(
            app_env=self.app_env, database_url=self.database_url,
            jwt_secret=self.jwt_secret_key.get_secret_value() if self.jwt_secret_key else None,
            jwt_algorithm=self.jwt_algorithm, bcrypt_rounds=self.bcrypt_rounds,
            cors_origins=self.cors_origin_list, ai_provider=self.ai_provider,
            mistral_api_key=self.mistral_api_key.get_secret_value() if self.mistral_api_key else None,
            simulate_payment_failure=self.simulate_payment_failure,
            seed_demo_data=bool(self.seed_demo_data),
            embedding_model=self.embedding_model,
            embedding_cache_directory=self.embedding_cache_directory,
            chroma_persist_directory=self.chroma_persist_directory,
            chroma_collection_name=self.chroma_collection_name,
            rag_chunk_size=self.rag_chunk_size,
            rag_chunk_overlap=self.rag_chunk_overlap,
            rag_top_k=self.rag_top_k,
            rag_relevance_threshold=self.rag_relevance_threshold)
        if errors:
            raise ValueError("; ".join(errors))
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_SIZE")
        self._warnings = warnings
        return self

    # --- derived values ---------------------------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return normalize_origins(self.cors_origins)

    @property
    def jwt_signing_key(self) -> str:
        """The JWT secret. Falls back to a fixed development value outside production only."""
        if self.jwt_secret_key and self.jwt_secret_key.get_secret_value():
            return self.jwt_secret_key.get_secret_value()
        return DEV_JWT_SECRET  # production validation guarantees a real secret was configured

    @property
    def should_seed_demo_data(self) -> bool:
        return self.seed_demo_data if self.seed_demo_data is not None else not self.is_production

    @property
    def escalation_limit(self) -> float:
        return 5000.0  # business rule from the assignment; deliberately not configurable via environment

    @property
    def startup_warnings(self) -> list[str]:
        return list(self._warnings)

    def secret_values(self) -> list[str]:
        """Every secret currently in use, for the log redaction filter. Never log or return this."""
        values = [self.jwt_signing_key, db_password(self.database_url) or ""]
        for s in (self.llm_api_key, self.mistral_api_key):
            if s:
                values.append(s.get_secret_value())
        return [v for v in values if v]

    def safe_summary(self) -> dict:
        """Configuration overview that is safe to log. Secrets appear only as configured yes/no."""
        return {
            "app_env": self.app_env, "log_level": self.log_level,
            "database": mask_url(self.database_url),
            "jwt_algorithm": self.jwt_algorithm, "jwt_secret_configured": bool(self.jwt_secret_key),
            "access_token_expire_minutes": self.access_token_expire_minutes,
            "bcrypt_rounds": self.bcrypt_rounds, "cors_origins": self.cors_origin_list,
            "ai_provider": self.ai_provider,
            "ollama_model": self.ollama_model if self.ai_provider == "ollama" else None,
            "mistral_model": self.mistral_model if self.ai_provider == "mistral" else None,
            "mistral_api_key_configured": bool(self.mistral_api_key),
            "seed_demo_data": self.should_seed_demo_data,
        }

    def __repr__(self) -> str:  # also what pydantic shows in validation errors
        return f"Settings({self.safe_summary()})"

    __str__ = __repr__


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        problems = []
        for err in e.errors():
            where = ".".join(str(p) for p in err["loc"]) or "settings"
            problems.append(f"{where}: {err['msg'].removeprefix('Value error, ')}")  # message only, never the input value
        raise ConfigurationError(problems) from None


settings = load_settings()
