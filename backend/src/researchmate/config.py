"""Typed application settings, read only from environment variables (optionally a git-ignored .env file).

See docs/configuration.md for every variable. Secrets are SecretStr so they are never printed or logged.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    TEST = "test"
    DEV = "dev"
    PROD = "prod"


class DbTarget(StrEnum):
    LOCAL = "local"  # plain Postgres + auth shim (tests, offline dev)
    SUPABASE = "supabase"


class StorageBackend(StrEnum):
    LOCAL = "local"
    SUPABASE = "supabase"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Environment = Environment.DEV
    debug: bool = False

    # database
    database_url: SecretStr | None = None
    db_target: DbTarget = DbTarget.LOCAL

    # supabase
    supabase_url: str | None = None
    supabase_jwks_url: str | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_secret_key: SecretStr | None = None

    # local JWT verification (ENVIRONMENT=test only)
    test_jwt_secret: SecretStr | None = None

    # storage
    storage_backend: StorageBackend = StorageBackend.LOCAL
    local_storage_dir: str = "./local_storage"

    # LLM processing (FD4: off unless explicitly enabled)
    external_llm_enabled: bool = False
    llm_role_qa: str | None = None
    llm_role_extract_cheap: str | None = None
    llm_role_extract_strong: str | None = None
    embedding_model: str | None = None
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: SecretStr | None = None

    # global spending limits (addendum D)
    global_daily_spend_limit_usd: Decimal | None = None
    global_monthly_spend_limit_usd: Decimal | None = None

    # upload / parser limits
    max_upload_mb: int = Field(default=50, gt=0)
    max_pages: int = Field(default=100, gt=0)
    parser_timeout_s: int = Field(default=60, gt=0)
    # address-space limit (RLIMIT_AS), not RSS: importing PyMuPDF + pydantic maps ~1.3 GB virtual (RSS ~160 MB)
    parser_memory_mb: int = Field(default=2048, ge=1536)

    cors_origins: list[str] = ["http://localhost:3000"]

    @model_validator(mode="after")
    def _check_environment_rules(self) -> Self:
        errors: list[str] = []
        if self.environment is Environment.TEST:
            if self.external_llm_enabled:
                errors.append("EXTERNAL_LLM_ENABLED must be false in test")
            if self.db_target is not DbTarget.LOCAL:
                errors.append("DB_TARGET must be local in test")
            if self.supabase_secret_key is not None:
                errors.append("SUPABASE_SECRET_KEY must not be set in test")
        else:
            if self.test_jwt_secret is not None:
                errors.append("TEST_JWT_SECRET is only allowed in test")
        if self.external_llm_enabled and (
            self.global_daily_spend_limit_usd is None or self.global_monthly_spend_limit_usd is None
        ):
            errors.append("global daily and monthly spend limits are required when EXTERNAL_LLM_ENABLED=true")
        if self.environment is Environment.PROD:
            if self.debug:
                errors.append("DEBUG must be false in prod")
            if "*" in self.cors_origins:
                errors.append("CORS_ORIGINS must not contain '*' in prod")
            for name in ("database_url", "supabase_url", "supabase_jwks_url", "supabase_secret_key"):
                if getattr(self, name) is None:
                    errors.append(f"{name.upper()} is required in prod")
        if errors:
            raise ValueError("; ".join(errors))
        return self

    def configured_names(self) -> list[str]:
        """Names of variables that are set — safe to log (no values)."""
        return sorted(k for k, v in self.model_dump().items() if v not in (None, False, [], ""))


@lru_cache
def get_settings() -> Settings:
    return Settings()
