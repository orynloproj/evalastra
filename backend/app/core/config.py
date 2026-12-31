from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Evalastra"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://evalastra_app:app@localhost:5433/evalastra"
    migration_database_url: str = (
        "postgresql+asyncpg://evalastra_migrator:migrator@localhost:5433/evalastra"
    )
    jwt_secret: str = "dev-only-change-me-evalastra-jwt-secret-32b"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    secret_encryption_key: str = "57tOu0TvgEUr9My0HhvAxKRvvCcFufq2QO-Y0IhYyWI="
    endpoint_allowlist: str = "mock-agent,localhost,127.0.0.1"
    allow_private_allowlisted_hosts: bool = True
    cors_origins: str = "http://localhost:3000"
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "evalastra"
    eval_executor: str = "inline"
    mock_agent_url: str = "http://localhost:8090"
    # Optional: rewrite localhost/127.0.0.1 agent URLs to a host-reachable base (Compose → Mac).
    host_agent_url: str | None = None
    redis_url: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    langfuse_host: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    seed_demo: bool = True
    otel_console: bool = False
    max_request_bytes: int = 2_000_000
    rate_limit_login: int = 30
    rate_limit_eval: int = 60
    sandbox_image: str = "python:3.12-slim"
    sandbox_backend: str = "docker"
    e2b_api_key: str | None = None

    @property
    def allowed_hosts(self) -> set[str]:
        return {item.strip().lower() for item in self.endpoint_allowlist.split(",") if item.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
