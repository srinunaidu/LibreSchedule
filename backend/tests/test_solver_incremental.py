# SPDX-License-Identifier: Apache-2.0
"""B18: incremental team-week regenerate (uses B17 team solve path)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date as _date
from datetime import time

import pytest
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services.solver import register_solver_handlers, solve_team_week
from sqlalchemy import select, text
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
def test_incremental_regenerate_only_target_team() -> None:
    _create_user("admin@example.com", "admin")
    with OrmSession(get_engine()) as db:
        from libreschedule.models.org import JobRole, ShiftBlock, ShiftTemplate, Site, Team
        from libreschedule.models.schedule import Schedule, ScheduleAssignment, ScheduleStatus
        from libreschedule.models.workforce import Employee, EmploymentStatus

        site = Site(code="S1", name="S1", timezone="UTC")
        db.add(site)
        db.flush()
        role = JobRole(code="R1", name="R1")
        db.add(role)
        db.flush()
        t1 = Team(site_id=site.id, code="T1", name="T1")
        t2 = Team(site_id=site.id, code="T2", name="T2")
        db.add_all([t1, t2])
        db.flush()
        block = ShiftBlock(
            site_id=site.id,
            code="DAY",
            name="Day",
            window_start=time(9, 0),
            window_end=time(17, 0),
        )
        db.add(block)
        db.flush()
        tmpl = ShiftTemplate(
            site_id=site.id,
            shift_block_id=block.id,
            code="D8",
            name="D8",
            start_time=time(9, 0),
            end_time=time(17, 0),
            duration_minutes=480,
            break_minutes=60,
        )
        db.add(tmpl)
        db.flush()
        e1 = Employee(
            site_id=site.id, team_id=t1.id, job_role_id=role.id,
            employee_number="E1", first_name="A", last_name="A",
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        e2 = Employee(
            site_id=site.id, team_id=t2.id, job_role_id=role.id,
            employee_number="E2", first_name="B", last_name="B",
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add_all([e1, e2])
        db.flush()
        sched = Schedule(
            site_id=site.id, week_start=_date.fromisoformat("2026-01-05"),
            version=1, status=ScheduleStatus.DRAFT,
        )
        db.add(sched)
        db.flush()
        # existing assignment for team 2 (should remain)
        a2 = ScheduleAssignment(
            schedule_id=sched.id, employee_id=e2.id, shift_template_id=tmpl.id,
            date=_date.fromisoformat("2026-01-05"), source="manual", locked=False,
        )
        db.add(a2)
        db.commit()
        schedule_id = sched.id
        team1_id = t1.id
        e2_id = e2.id

    # solve only team 1
    with OrmSession(get_engine()) as db:
        run, summary = solve_team_week(
            db,
            schedule_id=schedule_id,
            team_id=team1_id,
            actor_user_id=None,
            params={"demand_source": "none"},
        )
        db.commit()
        assert summary["team_id"] == team1_id

    # team 2 assignment unchanged
    with OrmSession(get_engine()) as db:
        from libreschedule.models.schedule import ScheduleAssignment

        rows = list(
            db.scalars(
                select(ScheduleAssignment).where(ScheduleAssignment.schedule_id == schedule_id)
            ).all()
        )
        t2_rows = [r for r in rows if r.employee_id == e2_id]
        assert len(t2_rows) == 1
        assert t2_rows[0].source == "manual"
        # team 1 may have solver rows or none (no demand) - but no team2 solver mutation
        assert all(r.employee_id != e2_id or r.source == "manual" for r in rows)


@requires_live_db
def test_incremental_regenerate_scope_conflict() -> None:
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
            site_id=site.id, week_start=_date.fromisoformat("2026-01-05"),
            version=1, status=ScheduleStatus.DRAFT,
        )
        db.add(sched)
        db.commit()
        schedule_id = sched.id
        team_id = team.id

    from libreschedule.services.solver import enqueue_solver_run

    with OrmSession(get_engine()) as db:
        enqueue_solver_run(db, schedule_id=schedule_id, team_id=team_id, created_by=None,
                           params={"demand_source": "none"}, idempotency_key="inc-k1")
        db.commit()

    from libreschedule.errors import ProblemError

    with OrmSession(get_engine()) as db:
        with pytest.raises(ProblemError) as ei:
            enqueue_solver_run(db, schedule_id=schedule_id, team_id=team_id, created_by=None,
                               params={"demand_source": "none"}, idempotency_key="inc-k2")
        assert ei.value.status == 409
