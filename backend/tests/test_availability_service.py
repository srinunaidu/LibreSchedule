# SPDX-License-Identifier: Apache-2.0
"""B08 unit tests for availability validation rules."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, time

import pytest
from libreschedule.db import get_engine
from libreschedule.errors import ProblemError
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule, RuleKind
from libreschedule.models.org import JobRole, Site, Team
from libreschedule.models.workforce import Employee, EmploymentStatus
from libreschedule.services.availability import (
    _is_exact_window,
    _windows_overlap,
    resolve_effective_availability,
    validate_rule_kind,
    validate_weekday,
    validate_window,
)
from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)


def test_validate_weekday_ok() -> None:
    for d in range(1, 8):
        assert validate_weekday(d) == d


@pytest.mark.parametrize("d", [0, 8, -1, 99])
def test_validate_weekday_reject(d: int) -> None:
    with pytest.raises(ProblemError) as ei:
        validate_weekday(d)
    assert ei.value.code == "validation_error"


def test_validate_rule_kind_ok() -> None:
    assert validate_rule_kind("available").value == "available"
    assert validate_rule_kind("unavailable").value == "unavailable"


def test_validate_rule_kind_reject() -> None:
    with pytest.raises(ProblemError) as ei:
        validate_rule_kind("maybe")
    assert ei.value.code == "validation_error"


def test_validate_window_ok() -> None:
    validate_window(start_time=None, end_time=None)
    validate_window(start_time=time(9, 0), end_time=time(17, 0))


def test_validate_window_null_pair_rejected() -> None:
    with pytest.raises(ProblemError) as ei:
        validate_window(start_time=time(9, 0), end_time=None)
    assert ei.value.code == "validation_error"
    with pytest.raises(ProblemError) as ei:
        validate_window(start_time=None, end_time=time(17, 0))
    assert ei.value.code == "validation_error"


def test_validate_window_order_rejected() -> None:
    with pytest.raises(ProblemError) as ei:
        validate_window(start_time=time(17, 0), end_time=time(9, 0))
    assert ei.value.code == "validation_error"
    with pytest.raises(ProblemError) as ei:
        validate_window(start_time=time(9, 0), end_time=time(9, 0))
    assert ei.value.code == "validation_error"


def test_windows_overlap() -> None:
    # disjoint
    assert not _windows_overlap(time(9, 0), time(10, 0), time(10, 0), time(11, 0))
    assert not _windows_overlap(time(10, 0), time(11, 0), time(9, 0), time(10, 0))
    # overlap
    assert _windows_overlap(time(9, 0), time(11, 0), time(10, 0), time(12, 0))
    # contained
    assert _windows_overlap(time(9, 0), time(17, 0), time(10, 0), time(11, 0))
    # full-day overlaps anything
    assert _windows_overlap(None, None, time(9, 0), time(10, 0))
    assert _windows_overlap(time(9, 0), time(10, 0), None, None)
    assert _windows_overlap(None, None, None, None)


def test_exact_window() -> None:
    assert _is_exact_window(time(9, 0), time(10, 0), time(9, 0), time(10, 0))
    assert _is_exact_window(None, None, None, None)
    assert not _is_exact_window(time(9, 0), time(10, 0), time(9, 0), time(11, 0))


# ---- DB-gated resolution tests (AC-B08-7) ----


@pytest.fixture(scope="module", autouse=True)
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture()
def db() -> Iterator[OrmSession]:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set")
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE availability_overrides, availability_rules, pattern_assignments, "
                "employee_skills, employees, shift_pattern_slots, shift_patterns, "
                "shift_templates, shift_blocks, teams, skills, job_roles, sites, "
                "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
            )
        )
    with OrmSession(get_engine()) as session:
        yield session
        session.rollback()


def _seed_employee(session: OrmSession) -> Employee:
    site = Site(code="S1", name="Site 1", timezone="UTC", active=True)
    role = JobRole(code="R1", name="Role 1")
    team = Team(site=site, code="T1", name="Team 1")
    session.add_all([site, role, team])
    session.flush()
    emp = Employee(
        employee_number="E1",
        first_name="A",
        last_name="B",
        site_id=site.id,
        team_id=team.id,
        job_role_id=role.id,
        employment_status=EmploymentStatus.ACTIVE,
        contracted_hours_per_week=40,
        max_hours_per_week=40,
    )
    session.add(emp)
    session.flush()
    return emp


@requires_live_db
def test_resolution_no_preference_when_empty(db: OrmSession) -> None:
    emp = _seed_employee(db)
    db.commit()
    got = resolve_effective_availability(
        db=db, employee_id=emp.id, on_date=date(2026, 12, 30)
    )  # Wed
    assert got == []


@requires_live_db
def test_resolution_uses_weekday_rule(db: OrmSession) -> None:
    emp = _seed_employee(db)
    db.add(
        AvailabilityRule(
            employee_id=emp.id,
            weekday=3,
            kind=RuleKind.AVAILABLE,
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
    )
    db.commit()
    got = resolve_effective_availability(
        db=db, employee_id=emp.id, on_date=date(2026, 12, 30)
    )  # Wed=3
    assert len(got) == 1
    assert got[0].source == "rule"
    assert got[0].kind == "available"
    assert got[0].start_time == time(9, 0)


@requires_live_db
def test_resolution_override_takes_precedence(db: OrmSession) -> None:
    emp = _seed_employee(db)
    db.add(
        AvailabilityRule(
            employee_id=emp.id,
            weekday=3,
            kind=RuleKind.AVAILABLE,
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
    )
    db.add(
        AvailabilityOverride(
            employee_id=emp.id,
            date=date(2026, 12, 30),
            kind=RuleKind.UNAVAILABLE,
            start_time=None,
            end_time=None,
            note="Holiday",
        )
    )
    db.commit()
    got = resolve_effective_availability(db=db, employee_id=emp.id, on_date=date(2026, 12, 30))
    assert len(got) == 1
    assert got[0].source == "override"
    assert got[0].kind == "unavailable"
    assert got[0].note == "Holiday"
