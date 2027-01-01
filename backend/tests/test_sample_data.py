# SPDX-License-Identifier: Apache-2.0
"""Tests for the sample-data seeder (Slice 6 / AC-7).

Pure-helper unit tests always run. Integration tests need PostgreSQL via
``DATABASE_URL`` (marked ``integration`` and skipped otherwise).
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta

import pytest
from libreschedule.errors import ProblemError
from libreschedule.models import (
    AvailabilityRule,
    DemandHistory,
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    PatternAssignment,
    ShiftBlock,
    Site,
    Skill,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
    User,
)
from libreschedule.sample_data import (
    DEFAULT_PRESET,
    SAMPLE_EMPLOYEE_PREFIX,
    availability_plan,
    build_parser,
    compute_weekly_hours,
    default_week_start,
    demand_headcount,
    sample_employee_specs,
    seed_sample_data,
    time_off_plan,
    week_starts_before,
)
from libreschedule.sample_data import main as sample_main
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as OrmSession

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)


# ---------------------------------------------------------------------------
# Unit tests (no database)
# ---------------------------------------------------------------------------


def test_default_week_start_snaps_to_monday() -> None:
    assert default_week_start(date(2026, 1, 5)) == date(2026, 1, 5)  # Monday
    assert default_week_start(date(2026, 1, 7)) == date(2026, 1, 5)  # Wednesday
    assert default_week_start(date(2026, 1, 11)) == date(2026, 1, 5)  # Sunday
    today_anchor = default_week_start()
    assert today_anchor.isoweekday() == 1
    assert today_anchor <= datetime.now(UTC).date()


def test_compute_weekly_hours() -> None:
    assert compute_weekly_hours([480] * 5, 1) == 40.0
    assert compute_weekly_hours([480] * 21, 3) == 56.0
    assert compute_weekly_hours([], 1) == 40.0
    assert compute_weekly_hours([480], 0) == 40.0


def test_sample_employee_specs_deterministic_and_unique() -> None:
    anchor = date(2026, 1, 5)
    specs = sample_employee_specs(12, base_hours=40.0, start_date=anchor)
    assert len(specs) == 12
    numbers = [s.employee_number for s in specs]
    assert numbers == [f"{SAMPLE_EMPLOYEE_PREFIX}{i:04d}" for i in range(1, 13)]
    assert len(set(numbers)) == 12
    emails = [s.email for s in specs]
    assert len(set(emails)) == 12
    for spec in specs:
        assert spec.first_name
        assert spec.last_name
        assert spec.contracted_hours_per_week == 40.0
        assert spec.contracted_hours_per_week <= spec.max_hours_per_week <= 168
        assert spec.seniority_date < anchor
    assert specs == sample_employee_specs(12, base_hours=40.0, start_date=anchor)


def test_sample_employee_specs_uses_pattern_hours() -> None:
    specs = sample_employee_specs(3, base_hours=56.0, start_date=date(2026, 1, 5))
    for spec in specs:
        assert spec.contracted_hours_per_week == 56.0
        assert spec.max_hours_per_week == 64.0


def test_availability_plan_valid_and_non_overlapping() -> None:
    valid_kinds = {"available", "unavailable"}
    for index in range(12):
        plan = availability_plan(index)
        assert 2 <= len(plan) <= 3
        seen: set[tuple[int, str]] = set()
        for item in plan:
            assert 1 <= item.weekday <= 7
            assert item.kind in valid_kinds
            assert (item.start_time is None) == (item.end_time is None)
            if item.start_time is not None and item.end_time is not None:
                assert item.start_time < item.end_time
            key = (item.weekday, item.kind)
            assert key not in seen
            seen.add(key)


def test_time_off_plan_spans_statuses() -> None:
    plan = time_off_plan()
    assert len(plan) == 6
    statuses = {item.status for item in plan}
    assert statuses == {
        TimeOffStatus.SUBMITTED,
        TimeOffStatus.APPROVED,
        TimeOffStatus.DECLINED,
        TimeOffStatus.CANCELLED,
    }
    assert {item.type_code for item in plan} <= {"VACATION", "SICK"}
    for item in plan:
        assert item.end_offset_days >= item.start_offset_days >= 0
        assert item.reason


def test_week_starts_before() -> None:
    anchor = date(2026, 1, 26)  # Monday
    weeks = week_starts_before(anchor, 4)
    assert weeks == [
        date(2025, 12, 29),
        date(2026, 1, 5),
        date(2026, 1, 12),
        date(2026, 1, 19),
    ]
    assert all(d.isoweekday() == 1 for d in weeks)
    assert all(d < anchor for d in weeks)
    assert week_starts_before(anchor, 0) == []


def test_demand_headcount_deterministic_and_bounded() -> None:
    for weekday in range(1, 8):
        for block_index in range(4):
            for week_index in range(6):
                value = demand_headcount(
                    weekday=weekday, block_index=block_index, week_index=week_index
                )
                assert 1 <= value <= 6
                assert value == demand_headcount(
                    weekday=weekday, block_index=block_index, week_index=week_index
                )
    with pytest.raises(ValueError):
        demand_headcount(weekday=0)
    with pytest.raises(ValueError):
        demand_headcount(weekday=8)


def test_cli_parser_defaults_and_options() -> None:
    parser = build_parser()
    defaults = parser.parse_args([])
    assert defaults.preset == DEFAULT_PRESET == "office-mon-fri"
    assert defaults.employees == 12
    assert defaults.weeks == 4
    assert defaults.start_date is None
    assert defaults.dry_run is False
    assert defaults.skip_preset is False

    parsed = parser.parse_args(
        [
            "--preset",
            "retail-7day",
            "--employees",
            "5",
            "--weeks",
            "2",
            "--start-date",
            "2026-01-07",
            "--dry-run",
            "--skip-preset",
        ]
    )
    assert parsed.preset == "retail-7day"
    assert parsed.employees == 5
    assert parsed.weeks == 2
    assert parsed.start_date == date(2026, 1, 7)
    assert parsed.dry_run is True
    assert parsed.skip_preset is True


def test_cli_parser_rejects_bad_date_and_preset() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--start-date", "not-a-date"])
    with pytest.raises(SystemExit):
        parser.parse_args(["--preset", "does-not-exist"])


def test_availability_plan_time_windows_are_time_objects() -> None:
    for item in availability_plan(0):
        if item.weekday in (6, 7):
            assert isinstance(item.start_time, time)
            assert isinstance(item.end_time, time)


# ---------------------------------------------------------------------------
# Integration tests (PostgreSQL required)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture
def clean_db(_migrate: None) -> Iterator[None]:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set")
    from libreschedule.db import get_engine

    with get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE demand_history, availability_overrides, availability_rules, "
                "time_off_days, time_off_requests, time_off_types, "
                "employee_skills, pattern_assignments, employees, "
                "holidays, settings, shift_pattern_slots, shift_patterns, shift_templates, "
                "shift_blocks, teams, skills, job_roles, sites, "
                "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
            )
        )
    yield


def _count(db: OrmSession, model: type[object]) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


@pytest.mark.integration
@requires_live_db
def test_seed_sample_data_idempotent(clean_db: None) -> None:
    from libreschedule.db import get_engine

    anchor = date(2026, 1, 5)
    with OrmSession(get_engine()) as db:
        first = seed_sample_data(
            db,
            preset="office-mon-fri",
            employee_count=12,
            weeks=4,
            start_date=anchor,
        )
        db.commit()

    assert first["preset"] == "office-mon-fri"
    assert first["preset_applied"] is True
    assert first["site"] == "MAIN"
    assert first["team"] == "GENERAL"
    assert first["job_role"] == "STAFF"
    assert first["pattern"] == "WEEKDAY-DAY"
    assert first["start_date"] == anchor.isoformat()
    assert first["employees_created"] == 12
    assert first["employees_skipped"] == 0
    assert first["employees_total"] == 12
    assert first["skills_created"] == 3
    assert first["employee_skills_created"] == 24
    assert first["assignments_created"] == 9
    assert first["availability_rules_created"] == 30
    assert first["time_off_types_created"] == 2
    assert first["time_off_created"] == 6
    assert first["demand_rows_created"] == 28
    assert first["demand_rows_updated"] == 0

    with OrmSession(get_engine()) as db:
        assert _count(db, Site) == 1
        assert _count(db, Employee) == 12
        assert _count(db, Skill) == 3
        assert _count(db, EmployeeSkill) == 24
        assert _count(db, PatternAssignment) == 9
        assert _count(db, AvailabilityRule) == 30
        assert _count(db, TimeOffType) == 2
        assert _count(db, TimeOffRequest) == 6
        assert _count(db, TimeOffDay) == 6
        assert _count(db, DemandHistory) == 28
        assert _count(db, ShiftBlock) == 1

        statuses = set(db.scalars(select(TimeOffRequest.status)).all())
        assert statuses == {
            TimeOffStatus.SUBMITTED,
            TimeOffStatus.APPROVED,
            TimeOffStatus.DECLINED,
            TimeOffStatus.CANCELLED,
        }
        employee = db.scalar(select(Employee).where(Employee.employee_number == "SAMPLE-0001"))
        assert employee is not None
        assert employee.email == "sample.employee1@example.com"
        assert employee.employment_status == EmploymentStatus.ACTIVE
        assert float(employee.contracted_hours_per_week) == 40.0
        assert float(employee.max_hours_per_week) == 48.0
        assert employee.site_id == 1
        assert employee.team_id is not None
        assignment = db.scalar(
            select(PatternAssignment).where(PatternAssignment.employee_id == employee.id)
        )
        assert assignment is not None
        assert assignment.effective_from == anchor
        assert assignment.effective_to is None

    # Second run must not duplicate anything.
    with OrmSession(get_engine()) as db:
        second = seed_sample_data(
            db,
            preset="office-mon-fri",
            employee_count=12,
            weeks=4,
            start_date=anchor,
        )
        db.commit()

    assert second["preset_applied"] is True
    assert second["preset_config"] is not None
    assert second["preset_config"]["created"] == 0
    assert second["employees_created"] == 0
    assert second["employees_skipped"] == 12
    assert second["employees_total"] == 12
    assert second["skills_created"] == 0
    assert second["employee_skills_created"] == 0
    assert second["employee_skills_skipped"] == 24
    assert second["assignments_created"] == 0
    assert second["assignments_skipped"] == 9
    assert second["availability_rules_created"] == 0
    assert second["availability_rules_skipped"] == 30
    assert second["time_off_types_created"] == 0
    assert second["time_off_created"] == 0
    assert second["time_off_skipped"] == 6
    assert second["demand_rows_created"] == 0
    assert second["demand_rows_updated"] == 0
    assert second["demand_rows_skipped"] == 28

    with OrmSession(get_engine()) as db:
        assert _count(db, Employee) == 12
        assert _count(db, EmployeeSkill) == 24
        assert _count(db, PatternAssignment) == 9
        assert _count(db, AvailabilityRule) == 30
        assert _count(db, TimeOffType) == 2
        assert _count(db, TimeOffRequest) == 6
        assert _count(db, TimeOffDay) == 6
        assert _count(db, DemandHistory) == 28

    # Third run with --skip-preset resolves existing config and still skips everything.
    with OrmSession(get_engine()) as db:
        third = seed_sample_data(
            db,
            preset="office-mon-fri",
            employee_count=12,
            weeks=4,
            start_date=anchor,
            skip_preset=True,
        )
        db.commit()
    assert third["preset_applied"] is False
    assert third["preset_config"] is None
    assert third["employees_created"] == 0
    assert third["employees_skipped"] == 12
    assert third["demand_rows_created"] == 0
    assert third["demand_rows_skipped"] == 28


@pytest.mark.integration
@requires_live_db
def test_seed_sample_data_dry_run_rolls_back(clean_db: None) -> None:
    from libreschedule.db import get_engine

    with OrmSession(get_engine()) as db:
        summary = seed_sample_data(
            db,
            preset="office-mon-fri",
            employee_count=6,
            weeks=2,
            start_date=date(2026, 1, 5),
            dry_run=True,
        )
    assert summary["dry_run"] is True
    assert summary["employees_created"] == 6
    assert summary["demand_rows_created"] == 14

    with OrmSession(get_engine()) as db:
        assert _count(db, Site) == 0
        assert _count(db, Employee) == 0
        assert _count(db, Skill) == 0
        assert _count(db, AvailabilityRule) == 0
        assert _count(db, TimeOffRequest) == 0
        assert _count(db, DemandHistory) == 0


@pytest.mark.integration
@requires_live_db
@pytest.mark.parametrize(
    ("preset", "team_code", "role_code", "pattern_code", "blocks", "hours"),
    [
        ("office-mon-fri", "GENERAL", "STAFF", "WEEKDAY-DAY", 1, 40.0),
        ("24x7-shift-ops", "OPS", "OPERATOR", "ROTATION-3W", 3, 56.0),
        ("retail-7day", "FLOOR", "ASSOCIATE", "RETAIL-WEEK", 2, 56.0),
    ],
)
def test_seed_sample_data_presets(
    clean_db: None,
    preset: str,
    team_code: str,
    role_code: str,
    pattern_code: str,
    blocks: int,
    hours: float,
) -> None:
    from libreschedule.db import get_engine

    with OrmSession(get_engine()) as db:
        summary = seed_sample_data(
            db,
            preset=preset,
            employee_count=4,
            weeks=2,
            start_date=date(2026, 1, 5),
        )
        db.commit()

    assert summary["site"] == "MAIN"
    assert summary["team"] == team_code
    assert summary["job_role"] == role_code
    assert summary["pattern"] == pattern_code
    assert summary["employees_created"] == 4
    assert summary["assignments_created"] == 3  # ceil(0.75 * 4)
    assert summary["demand_rows_created"] == 2 * 7 * blocks

    with OrmSession(get_engine()) as db:
        employee = db.scalar(select(Employee).where(Employee.employee_number == "SAMPLE-0001"))
        assert employee is not None
        assert float(employee.contracted_hours_per_week) == hours
        assert _count(db, DemandHistory) == 2 * 7 * blocks


@pytest.mark.integration
@requires_live_db
def test_seed_with_existing_admin_uses_approval_service(clean_db: None) -> None:
    from libreschedule.db import get_engine

    with OrmSession(get_engine()) as db:
        admin = User(
            email="sample-admin@example.com",
            display_name="Sample Admin",
            password_hash="not-a-real-hash",
            role_code="admin",
            active=True,
            must_change_password=False,
        )
        db.add(admin)
        db.commit()
        admin_id = admin.id

    with OrmSession(get_engine()) as db:
        summary = seed_sample_data(
            db,
            preset="office-mon-fri",
            employee_count=6,
            weeks=1,
            start_date=date(2026, 1, 5),
        )
        db.commit()

    assert summary["time_off_created"] == 6
    with OrmSession(get_engine()) as db:
        approved = list(
            db.scalars(
                select(TimeOffRequest).where(TimeOffRequest.status == TimeOffStatus.APPROVED)
            ).all()
        )
        assert len(approved) == 2
        for req in approved:
            assert req.decided_by == admin_id
            assert req.decided_at is not None
            day_count = int(
                db.scalar(
                    select(func.count())
                    .select_from(TimeOffDay)
                    .where(TimeOffDay.request_id == req.id)
                )
                or 0
            )
            span = (req.end_date - req.start_date).days + 1
            assert day_count == span


@pytest.mark.integration
@requires_live_db
def test_seed_skip_preset_without_org_fails_clearly(clean_db: None) -> None:
    from libreschedule.db import get_engine

    with OrmSession(get_engine()) as db:
        with pytest.raises(ProblemError) as exc_info:
            seed_sample_data(
                db,
                preset="office-mon-fri",
                employee_count=2,
                weeks=1,
                start_date=date(2026, 1, 5),
                skip_preset=True,
            )
        assert exc_info.value.code == "org_not_configured"
        assert exc_info.value.status == 409

    with OrmSession(get_engine()) as db:
        assert _count(db, Site) == 0
        assert _count(db, Employee) == 0


@pytest.mark.integration
@requires_live_db
def test_seed_cli_main(clean_db: None, capsys: pytest.CaptureFixture[str]) -> None:
    from libreschedule.db import get_engine

    args = [
        "--preset",
        "office-mon-fri",
        "--employees",
        "4",
        "--weeks",
        "2",
        "--start-date",
        "2026-01-05",
    ]
    rc = sample_main(args)
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0
    assert out["ok"] is True
    assert out["dry_run"] is False
    assert out["employees_created"] == 4
    assert out["demand_rows_created"] == 14

    rc_second = sample_main(args)
    out_second = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc_second == 0
    assert out_second["ok"] is True
    assert out_second["employees_created"] == 0
    assert out_second["employees_skipped"] == 4
    assert out_second["demand_rows_created"] == 0
    assert out_second["demand_rows_skipped"] == 14

    rc_dry = sample_main([*args, "--dry-run"])
    out_dry = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc_dry == 0
    assert out_dry["dry_run"] is True
    assert out_dry["employees_created"] == 0

    with OrmSession(get_engine()) as db:
        assert _count(db, Employee) == 4
        assert _count(db, DemandHistory) == 14

    # Error path: --skip-preset on an empty DB exits non-zero with JSON on stderr.
    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE sites RESTART IDENTITY CASCADE"))
    rc_err = sample_main(["--skip-preset", "--employees", "1", "--weeks", "0"])
    captured = capsys.readouterr()
    assert rc_err == 2
    err = json.loads(captured.err.strip().splitlines()[-1])
    assert err["ok"] is False
    assert err["code"] == "org_not_configured"


def test_time_off_plan_offsets_are_within_one_quarter() -> None:
    for item in time_off_plan():
        assert 0 <= item.start_offset_days <= 42
        assert item.end_offset_days - item.start_offset_days <= 7


def test_week_starts_anchor_monday_math() -> None:
    anchor = date(2026, 1, 5)
    assert anchor - timedelta(weeks=1) == date(2025, 12, 29)
    assert week_starts_before(anchor, 1) == [date(2025, 12, 29)]
