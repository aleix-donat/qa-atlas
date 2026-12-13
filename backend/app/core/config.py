"""Environment-driven configuration. Secrets are never given usable defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="QA_ATLAS_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/qa_atlas.db"
    data_dir: Path = Path("./data")
    # "role:token" pairs, comma separated. Empty => API refuses all requests (fail closed).
    tokens: str = ""
    # Hosts bootstrapped into the allowlist (local demo only). "host:port" comma separated.
    bootstrap_targets: str = "127.0.0.1:8100,localhost:8100"
    bootstrap_allow_private: bool = True

    # execution limits (system level; changed only through an approved ChangeRequest)
    max_concurrent_executions: int = Field(2, ge=1, le=8)
    max_concurrent_browsers: int = Field(2, ge=1, le=8)
    test_timeout_seconds: int = Field(45, ge=5, le=300)
    execution_timeout_seconds: int = Field(600, ge=30, le=3600)
    max_retries: int = Field(1, ge=0, le=3)
    explore_max_pages: int = Field(15, ge=1, le=100)
    explore_max_actions: int = Field(60, ge=1, le=500)
    explore_max_seconds: int = Field(120, ge=10, le=900)

    # retention
    artifact_retention_days: int = Field(14, ge=1, le=365)

    # AI
    ai_provider: str = "auto"  # auto | anthropic | mock
    anthropic_api_key: str = ""
    ai_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 30.0
    ai_max_retries: int = 2
    ai_max_output_tokens: int = 1500
    # USD per million tokens; estimates only, verify against current pricing
    ai_price_input_per_mtok: float = 3.0
    ai_price_output_per_mtok: float = 15.0

    repo_roots: str = ""  # comma separated local directories git sources may read
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: str = "INFO"
    static_dir: str = ""  # built frontend; when set the API also serves the SPA
    auto_create_schema: bool = False  # dev convenience; production uses alembic
    headless: bool = True
    browser_no_sandbox: bool = False  # only enable inside containers; see SECURITY.md

    @property
    def artifacts_dir(self) -> Path:
        return self.data_dir / "artifacts"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
