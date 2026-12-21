"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvironmentType = Literal["development", "staging", "production"]
LogFormatType = Literal["console", "json"]

_DEFAULT_DEV_JWT_SECRET = "dev-only-change-me-before-production"
_DEFAULT_SYSTEM_PROMPT = (
    "You are Nexus AI, a concise, accurate, and helpful AI assistant. "
    "Answer clearly, structure complex explanations cleanly, and state explicitly "
    "when you do not have enough information to be certain."
)


class Settings(BaseSettings):
    """Typed runtime configuration for the Nexus AI backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Nexus AI")
    app_version: str = Field(default="1.0.0")
    environment: EnvironmentType = Field(default="development")
    debug: bool = Field(default=False)

    log_level: str = Field(default="INFO")
    log_format: LogFormatType = Field(default="console")

    api_v1_prefix: str = Field(default="/api/v1")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Database (Phase 2)
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5433/Agentic_RAG"
    )
    db_echo: bool = Field(default=False)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)

    # Authentication (Phase 2)
    jwt_secret_key: str = Field(default=_DEFAULT_DEV_JWT_SECRET)
    jwt_algorithm: str = Field(default="HS256")
    jwt_access_token_expire_minutes: int = Field(default=720, ge=5, le=43200)

    # LLM Runtime (Phase 3)
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_chat_model: str = Field(default="gemma3:1B")
    ollama_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    chat_history_window: int = Field(default=24, ge=2, le=100)
    chat_default_system_prompt: str = Field(default=_DEFAULT_SYSTEM_PROMPT)

    # Document RAG & Embeddings (Phase 4)
    ollama_embed_model: str = Field(default="nomic-embed-text")
    embedding_dimensions: int = Field(default=768, ge=64, le=4096)
    rag_chunk_size: int = Field(default=800, ge=150, le=4000)
    rag_chunk_overlap: int = Field(default=120, ge=0, le=1000)
    rag_top_k: int = Field(default=4, ge=1, le=20)
    rag_min_score: float = Field(default=0.50, ge=0.0, le=1.0)
    max_upload_size_bytes: int = Field(default=15 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # Live External API Tools (Phase 5)
    live_api_timeout_seconds: float = Field(default=15.0, ge=2.0, le=60.0)
    github_api_base_url: str = Field(default="https://api.github.com")
    github_token: str = Field(default="")
    open_meteo_base_url: str = Field(default="https://api.open-meteo.com/v1")
    open_meteo_geocoding_url: str = Field(default="https://geocoding-api.open-meteo.com/v1")
    frankfurter_base_url: str = Field(default="https://api.frankfurter.dev/v1")
    nasa_api_base_url: str = Field(default="https://api.nasa.gov")
    nasa_api_key: str = Field(default="DEMO_KEY")

    # Persistent Memory (Phase 6)
    memory_top_k: int = Field(default=4, ge=1, le=20)
    memory_min_score: float = Field(default=0.25, ge=0.0, le=1.0)
    memory_auto_extract: bool = Field(default=True)
    memory_short_term_preview_turns: int = Field(default=8, ge=2, le=40)

    # LangGraph Agent Orchestration (Phase 7)
    agent_max_retries: int = Field(default=1, ge=0, le=3)
    agent_enable_llm_planner: bool = Field(default=True)

    # Hybrid Retrieval & Reranking (Phase 8)
    rag_hybrid_enabled: bool = Field(default=True)
    rag_rerank_enabled: bool = Field(default=True)
    rag_dense_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    rag_sparse_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    rag_phrase_weight: float = Field(default=0.10, ge=0.0, le=1.0)

    # Security Hardening & Rate Limiting (Phase 9)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_auth_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_api_per_minute: int = Field(default=120, ge=1, le=5000)
    trust_proxy_headers: bool = Field(default=False)
    trusted_hosts: list[str] = Field(default_factory=list)
    security_hsts_enabled: bool = Field(default=False)

    @field_validator("api_v1_prefix")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        cleaned = "/" + value.strip("/")
        return cleaned if cleaned != "/" else "/api/v1"

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        return value.upper()

    @field_validator("database_url")
    @classmethod
    def strip_database_url(cls, value: str) -> str:
        return value.strip()

    @field_validator("ollama_base_url")
    @classmethod
    def normalize_ollama_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("cors_origins", "trusted_hosts", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a list or comma-separated string")

    @field_validator(
        "github_api_base_url",
        "open_meteo_base_url",
        "open_meteo_geocoding_url",
        "frankfurter_base_url",
        "nasa_api_base_url",
        mode="before",
    )
    @classmethod
    def _strip_external_base_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("github_token", mode="before")
    @classmethod
    def _strip_github_token(cls, value: str | None) -> str:
        return (value or "").strip()

    @field_validator("nasa_api_key", mode="before")
    @classmethod
    def _default_nasa_api_key(cls, value: str | None) -> str:
        cleaned = (value or "").strip()
        return cleaned or "DEMO_KEY"

    @model_validator(mode="after")
    def validate_rag_and_secrets(self) -> "Settings":
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_SIZE")
        if self.environment == "production":
            if (
                not self.jwt_secret_key
                or self.jwt_secret_key == _DEFAULT_DEV_JWT_SECRET
                or len(self.jwt_secret_key) < 32
            ):
                raise ValueError(
                    "Production environment requires JWT_SECRET_KEY (>= 32 chars) "
                    "set via environment"
                )
            if "*" in self.cors_origins:
                raise ValueError("Production environment disallows wildcard '*' in CORS_ORIGINS")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
