"""Central configuration, loaded from environment variables.

In Kubernetes these values come from a ConfigMap (non-secret) and a Secret
(DeepSeek key, DB password). The DeepSeek key and DB password are injected from
AWS Secrets Manager via IRSA + the External Secrets Operator (see k8s/).
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_name: str = "flora-medica"
    environment: str = Field(default="production")
    log_level: str = Field(default="INFO")

    # --- DeepSeek (OpenAI-compatible) ---
    deepseek_api_key: str = Field(default="", alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(default="https://api.deepseek.com", alias="DEEPSEEK_BASE_URL")
    deepseek_model: str = Field(default="deepseek-chat", alias="DEEPSEEK_MODEL")
    llm_temperature: float = Field(default=0.2)
    llm_max_tokens: int = Field(default=1024)

    # --- RAG / embeddings ---
    embedding_model: str = Field(default="BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL")
    embedding_dim: int = Field(default=384, alias="EMBEDDING_DIM")
    rag_top_k: int = Field(default=4, alias="RAG_TOP_K")

    # --- Postgres / pgvector (Amazon RDS) ---
    pg_host: str = Field(default="localhost", alias="PG_HOST")
    pg_port: int = Field(default=5432, alias="PG_PORT")
    pg_database: str = Field(default="floramedica", alias="PG_DATABASE")
    pg_user: str = Field(default="floramedica", alias="PG_USER")
    pg_password: str = Field(default="", alias="PG_PASSWORD")
    pg_sslmode: str = Field(default="require", alias="PG_SSLMODE")

    # --- Auth (Amazon Cognito OIDC) ---
    oidc_enabled: bool = Field(default=True, alias="OIDC_ENABLED")
    oidc_issuer: str = Field(default="", alias="OIDC_ISSUER")
    oidc_audience: str = Field(default="", alias="OIDC_AUDIENCE")
    oidc_jwks_url: str = Field(default="", alias="OIDC_JWKS_URL")
    # Optional allow-list of Cognito groups permitted to use the agent.
    oidc_allowed_groups: str = Field(default="", alias="OIDC_ALLOWED_GROUPS")

    # --- MCP ---
    # Comma-separated list of remote MCP server base URLs (streamable HTTP).
    mcp_server_urls: str = Field(default="", alias="MCP_SERVER_URLS")
    mcp_enabled: bool = Field(default=True, alias="MCP_ENABLED")

    # --- Observability ---
    otel_exporter_otlp_endpoint: str = Field(
        default="http://otel-collector.observability:4317", alias="OTEL_EXPORTER_OTLP_ENDPOINT"
    )
    otel_service_name: str = Field(default="flora-medica", alias="OTEL_SERVICE_NAME")
    metrics_enabled: bool = Field(default=True, alias="METRICS_ENABLED")

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.pg_user}:{self.pg_password}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_database}?sslmode={self.pg_sslmode}"
        )

    @property
    def allowed_groups(self) -> list[str]:
        return [g.strip() for g in self.oidc_allowed_groups.split(",") if g.strip()]

    @property
    def mcp_urls(self) -> list[str]:
        return [u.strip() for u in self.mcp_server_urls.split(",") if u.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
