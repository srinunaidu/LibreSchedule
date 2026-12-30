# SPDX-License-Identifier: Apache-2.0
"""Readiness checks: DB round-trip and Alembic schema head."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from libreschedule.db import get_alembic_head, get_engine
from libreschedule.errors import ProblemError

CODE_DB_UNAVAILABLE = "db_unavailable"
CODE_MIGRATION_BEHIND = "migration_behind"
CODE_MIGRATION_HEAD_UNKNOWN = "migration_head_unknown"


@dataclass(frozen=True)
class ReadinessStatus:
    """Outcome of a readiness evaluation."""

    ok: bool
    code: str | None = None
    detail: str | None = None


def check_schema_alignment(current: str | None, head: str | None) -> ReadinessStatus:
    """Compare the DB's ``alembic_version`` with the code's head revision."""
    if head is None:
        return ReadinessStatus(
            ok=False,
            code=CODE_MIGRATION_HEAD_UNKNOWN,
            detail="Database migration head could not be determined.",
        )
    if current != head:
        return ReadinessStatus(
            ok=False,
            code=CODE_MIGRATION_BEHIND,
            detail="Database schema is not at the latest migration.",
        )
    return ReadinessStatus(ok=True)


def evaluate_readiness(engine: Engine | None = None, head: str | None = None) -> ReadinessStatus:
    """Run ``SELECT 1`` and verify the DB is at the Alembic head revision."""
    try:
        active_engine = engine if engine is not None else get_engine()
    except Exception:  # noqa: BLE001 - readiness must never raise internals
        return ReadinessStatus(
            ok=False, code=CODE_DB_UNAVAILABLE, detail="Database is unavailable."
        )

    current: str | None = None
    try:
        with active_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            try:
                current = (
                    connection.execute(text("SELECT version_num FROM alembic_version"))
                    .scalars()
                    .first()
                )
            except SQLAlchemyError:
                # Table missing or unreadable: treat as "not migrated yet".
                current = None
    except Exception:  # noqa: BLE001 - any connection failure is a 503, never a 500
        return ReadinessStatus(
            ok=False, code=CODE_DB_UNAVAILABLE, detail="Database is unavailable."
        )

    if head is None:
        try:
            head = get_alembic_head()
        except Exception:  # noqa: BLE001 - missing alembic config is a readiness failure
            head = None
    return check_schema_alignment(current, head)


def require_ready() -> None:
    """FastAPI dependency: raise 503 problem+json unless the app is ready."""
    status = evaluate_readiness()
    if not status.ok:
        raise ProblemError(
            status=503,
            code=status.code or CODE_DB_UNAVAILABLE,
            detail=status.detail or "Service is not ready.",
        )
