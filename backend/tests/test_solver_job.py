# SPDX-License-Identifier: Apache-2.0
"""B17 integration: solver job handler registration/scope."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date as _date

import pytest
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import get_handler, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services.solver import (
    KIND_SOLVER_RUN,
    enqueue_solver_run,
    register_solver_handlers,
)
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

PASSWORD = "CorrectHorseBatteryStaple"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        with get_engine().begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE jobs, schedule_change_requests, solver_runs, "
                    "schedule_assignments, schedules, "
                    "forecast_evaluations, forecasts, forecast_overrides, forecast_runs, "
                    "demand_history, holidays, settings, "
                    "pattern_assignments, employee_skills, employees, "
                    "shift_pattern_slots, shift_patterns, shift_templates, "
                    "shift_blocks, teams, skills, job_roles, sites, "
                    "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
                )
            )
    yield


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    register_solver_handlers()
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


def _create_user(email: str, role: str) -> int:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            active=True,
            must_change_password=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)


@requires_live_db
def test_solver_handler_registered() -> None:
    register_builtin_handlers()
    assert get_handler(KIND_SOLVER_RUN) is not None


@requires_live_db
def test_enqueue_solver_run_scope_conflict() -> None:
    # minimal setup via direct DB
    with OrmSession(get_engine()) as db:
        from libreschedule.models.org import Site, Team
        from libreschedule.models.schedule import Schedule, ScheduleStatus

        site = Site(code="S1", name="S1", timezone="UTC")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="T1")
        db.add(team)
        db.flush()
        sched = Schedule(
            site_id=site.id,
            week_start=date_from_iso("2026-01-05"),
            version=1,
            status=ScheduleStatus.DRAFT,
        )
        db.add(sched)
        db.commit()
        schedule_id = sched.id
        team_id = team.id

    with OrmSession(get_engine()) as db:
        run1, job1 = enqueue_solver_run(
            db,
            schedule_id=schedule_id,
            team_id=team_id,
            created_by=None,
            params={"demand_source": "none"},
            idempotency_key="k1",
        )
        db.commit()

    # second enqueue same scope without idempotency should conflict
    from libreschedule.errors import ProblemError

    with OrmSession(get_engine()) as db:
        with pytest.raises(ProblemError) as ei:
            enqueue_solver_run(
                db,
                schedule_id=schedule_id,
                team_id=team_id,
                created_by=None,
                params={"demand_source": "none"},
                idempotency_key="k2",
            )
        assert ei.value.status == 409



def date_from_iso(s: str):
    return _date.fromisoformat(s)
