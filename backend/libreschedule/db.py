# SPDX-License-Identifier: Apache-2.0
"""Database engine, declarative base, and Alembic helpers."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase

from libreschedule.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models (empty at B01 by design)."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create the SQLAlchemy 2 engine lazily (no connection at import time)."""
    settings = get_settings()
    kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_size": 5,
        "max_overflow": 5,
        "connect_args": {"connect_timeout": 5},
    }
    return create_engine(settings.database_url, **kwargs)


def dispose_engine() -> None:
    """Dispose the cached engine (tests / shutdown)."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


def find_alembic_ini() -> Path:
    """Locate alembic.ini: ALEMBIC_CONFIG env, cwd, or the backend/ package root."""
    override = os.environ.get("ALEMBIC_CONFIG")
    if override:
        return Path(override)
    candidates = (
        Path.cwd() / "alembic.ini",
        Path(__file__).resolve().parents[1] / "alembic.ini",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def get_alembic_head(ini_path: Path | None = None) -> str | None:
    """Compute the Alembic head revision from the migration scripts."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    path = ini_path or find_alembic_ini()
    config = Config(str(path))
    script = ScriptDirectory.from_config(config)
    head: str | None = script.get_current_head()
    return head
