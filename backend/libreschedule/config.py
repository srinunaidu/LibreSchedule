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
    """Runtime configuration. Env vars: DATABASE_URL, APP_VERSION, LOG_LEVEL, ..."""

    model_config = SettingsConfigDict(case_sensitive=False, extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    app_version: str = Field(default_factory=detect_package_version)
    log_level: str = "INFO"

    # --- Auth / sessions / security (B02). Defaults are local-dev only; never real secrets. ---
    base_url: str = "http://localhost:8080"
    session_cookie_name: str = "ls_session"
    session_idle_hours: int = 12
    session_absolute_hours: int = 168  # 7 days
    reset_token_ttl_hours: int = 24
    invite_token_ttl_hours: int = 168  # 7 days
    argon2_memory_kib: int = 65536  # 64 MiB
    argon2_iterations: int = 3
    argon2_parallelism: int = 4
    argon2_hash_len: int = 32
    argon2_salt_len: int = 16
    password_min_length: int = 12
    lockout_max_failures: int = 15
    lockout_minutes: int = 15
    login_rate_limit_per_ip: int = 10
    login_rate_limit_per_account: int = 5
    rate_limit_window_seconds: int = 60

    # --- Signup (B03a) ---
    signup_rate_limit_per_ip_per_minute: int = 5
    signup_rate_limit_per_ip_per_hour: int = 20
    signup_rate_limit_window_minute_seconds: int = 60
    signup_rate_limit_window_hour_seconds: int = 3600
    # Public community invite included in signup confirmation/approval emails.
    discord_invite_url: str = "https://discord.gg/mjJUwZjWEw"

    # --- SMTP (optional; B03a) ---
    # Default on per owner request, but mailer is a no-op when not configured.
    smtp_enabled: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "noreply@example.invalid"
    smtp_tls: bool = True
    smtp_timeout_seconds: int = 10

    # --- Job worker (B04) ---
    worker_poll_seconds: float = 2.0
    job_max_attempts: int = 3
    job_heartbeat_seconds: float = 15.0
    job_stale_seconds: float = 120.0
    job_cancel_grace_seconds: float = 15.0
    worker_id: str = ""

    # --- Backups / update check (B11) ---
    backup_dir: str = "backups"
    backup_retention_days: int = 30
    update_check_enabled: bool = True
    update_check_repo: str = "srinunaidu/LibreSchedule"
    update_check_url: str = ""  # override; empty => derived from repo
    update_check_timeout_seconds: float = 5.0
    git_sha: str = ""

    # --- Portal-triggered update (OPS-1, Tier 1) ---
    # Disabled by default; requires host updater configured on VPS.
    update_apply_enabled: bool = False
    updater_url: str = "http://127.0.0.1:9123"
    updater_token: str = ""
    update_apply_timeout_seconds: float = 300.0

    # --- Imports (B12) ---
    data_dir: str = "data"
    upload_max_mb: int = 50
    upload_retention_days: int = 30

    # --- Solver orchestration (B18) ---
    solver_parallelism: int = 2
    solver_site_week_time_limit_s: int = 120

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
