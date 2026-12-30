# SPDX-License-Identifier: Apache-2.0
"""Application settings loaded from the environment."""

from __future__ import annotations

from functools import lru_cache
from importlib import metadata

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Local development default only; every deployed environment sets DATABASE_URL.
DEFAULT_DATABASE_URL = "postgresql+psycopg://libreschedule:libreschedule@localhost:5432/libreschedule"

VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def detect_package_version() -> str:
    """Return the installed package version, or a dev fallback."""
    try:
        return metadata.version("libreschedule")
    except metadata.PackageNotFoundError:
        return "0.0.0+dev"


class Settings(BaseSettings):
    """Runtime configuration. Env vars: DATABASE_URL, APP_VERSION, LOG_LEVEL."""

    model_config = SettingsConfigDict(case_sensitive=False, extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    app_version: str = Field(default_factory=detect_package_version)
    log_level: str = "INFO"

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in VALID_LOG_LEVELS:
            allowed = ", ".join(sorted(VALID_LOG_LEVELS))
            raise ValueError(f"LOG_LEVEL must be one of: {allowed}")
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings instance (call ``get_settings.cache_clear()`` in tests)."""
    return Settings()
