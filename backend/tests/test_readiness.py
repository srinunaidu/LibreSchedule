# SPDX-License-Identifier: Apache-2.0
"""Unit tests for readiness evaluation and Alembic head comparison."""

from __future__ import annotations

from typing import cast

import pytest
from libreschedule import readiness
from libreschedule.db import get_alembic_head
from libreschedule.readiness import (
    CODE_DB_UNAVAILABLE,
    CODE_MIGRATION_BEHIND,
    CODE_MIGRATION_HEAD_UNKNOWN,
    check_schema_alignment,
    evaluate_readiness,
)
from sqlalchemy import Engine

from tests.fakes import FakeEngine, connection_refused


def test_schema_alignment_ok_when_current_equals_head() -> None:
    status = check_schema_alignment("0001_baseline", "0001_baseline")
    assert status.ok
    assert status.code is None


@pytest.mark.parametrize("current", [None, "", "0000_previous", "0002_future"])
def test_schema_alignment_behind_when_current_differs(current: str | None) -> None:
    status = check_schema_alignment(current, "0001_baseline")
    assert not status.ok
    assert status.code == CODE_MIGRATION_BEHIND
    assert "0001_baseline" not in (status.detail or "")


def test_schema_alignment_unknown_head() -> None:
    status = check_schema_alignment("0001_baseline", None)
    assert not status.ok
    assert status.code == CODE_MIGRATION_HEAD_UNKNOWN


def test_evaluate_readiness_ok_at_head() -> None:
    engine = FakeEngine(current="0001_baseline")
    status = evaluate_readiness(engine=cast(Engine, engine), head="0001_baseline")
    assert status.ok
    assert engine.connections
    assert engine.connections[0].statements[0].strip().upper() == "SELECT 1"


def test_evaluate_readiness_db_unavailable_on_connect_error() -> None:
    engine = FakeEngine(connect_error=connection_refused())
    status = evaluate_readiness(engine=cast(Engine, engine), head="0001_baseline")
    assert not status.ok
    assert status.code == CODE_DB_UNAVAILABLE
    assert "refused" not in (status.detail or "").lower()


def test_evaluate_readiness_migration_behind() -> None:
    engine = FakeEngine(current="0000_previous")
    status = evaluate_readiness(engine=cast(Engine, engine), head="0001_baseline")
    assert not status.ok
    assert status.code == CODE_MIGRATION_BEHIND


def test_evaluate_readiness_missing_alembic_version_table_is_behind() -> None:
    engine = FakeEngine(current=None, fail_on_version=True)
    status = evaluate_readiness(engine=cast(Engine, engine), head="0001_baseline")
    assert not status.ok
    assert status.code == CODE_MIGRATION_BEHIND


def test_evaluate_readiness_uses_configured_engine_and_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = FakeEngine(current="0001_baseline")
    monkeypatch.setattr(readiness, "get_engine", lambda: cast(Engine, engine))
    monkeypatch.setattr(readiness, "get_alembic_head", lambda: "0001_baseline")
    status = evaluate_readiness()
    assert status.ok


def test_evaluate_readiness_unknown_head_when_alembic_config_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = FakeEngine(current="0001_baseline")
    monkeypatch.setattr(readiness, "get_engine", lambda: cast(Engine, engine))
    monkeypatch.setattr(readiness, "get_alembic_head", lambda: None)
    status = evaluate_readiness()
    assert not status.ok
    assert status.code == CODE_MIGRATION_HEAD_UNKNOWN


def test_alembic_head_is_latest_migration() -> None:
    assert get_alembic_head() == "0017_demand_history_intervals"
