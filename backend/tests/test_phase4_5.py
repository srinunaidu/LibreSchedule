# SPDX-License-Identifier: Apache-2.0
"""Phase 4/5 tests: FK hardening, XLSX/analytics, automation, compliance, validation data."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext, get_handler, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    Job,
    JobRole,
    Notification,
    ReportRun,
    Schedule,
    ScheduleAssignment,
    ScheduleEditAudit,
    ScheduleStatus,
    ShiftBlock,
    ShiftTemplate,
    Site,
    Team,
    User,
)
from libreschedule.services.schedule_audit import (
    record_schedule_edit_audit,
    verify_audit_chain,
)
from libreschedule.validation_employees import apply_validation_data
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

PASSWORD = "CorrectHorseBatteryStaple"
FUTURE_WEEK = "2099-01-05"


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
                    "TRUNCATE report_runs, job_schedules, jobs, notifications, "
                    "schedule_edit_audits, schedule_change_requests, solver_runs, "
                    "schedule_assignments, schedules, forecast_evaluations, "
                    "forecast_overrides, forecasts, forecast_runs, "
                    "demand_history_intervals, demand_template_rows, demand_templates, "
                    "demand_history, time_off_days, time_off_requests, time_off_types, "
                    "availability_overrides, availability_rules, pattern_assignments, "
                    "employee_skills, employees, shift_pattern_slots, shift_patterns, "
                    "shift_templates, shift_blocks, skills, job_roles, teams, sites, "
                    "announcements, manager_scopes, audit_log, user_tokens, sessions, users "
                    "RESTART IDENTITY CASCADE"
                )
            )
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limiters() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


def _create_user(email: str, role: str, employee_id: int | None = None) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            employee_id=employee_id,
            active=True,
            must_change_password=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _seed_org(week: str = FUTURE_WEEK, published: bool = True) -> dict[str, Any]:
    with OrmSession(get_engine()) as db:
        site = Site(code="S1", name="Site 1", timezone="UTC", address="Bengaluru, India")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="Team 1")
        db.add(team)
        role = JobRole(code="OPS", name="Operations")
        db.add(role)
        db.flush()
        block = ShiftBlock(
            site_id=site.id, code="DAY", name="Day", window_start=time(6, 0), window_end=time(18, 0)
        )
        db.add(block)
        db.flush()
        tmpl = ShiftTemplate(
            site_id=site.id,
            shift_block_id=block.id,
            code="D8",
            name="Day 8h",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=False,
        )
        db.add(tmpl)
        db.flush()
        emp = Employee(
            employee_number="E1",
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add(emp)
        db.flush()
        sch = Schedule(
            site_id=site.id,
            week_start=date.fromisoformat(week),
            version=1,
            status=ScheduleStatus.PUBLISHED if published else ScheduleStatus.DRAFT,
            published_at=datetime.now(UTC) if published else None,
        )
        db.add(sch)
        db.flush()
        assignment = ScheduleAssignment(
            schedule_id=sch.id,
            employee_id=emp.id,
            shift_template_id=tmpl.id,
            date=date.fromisoformat(week),
            source="manual",
        )
        db.add(assignment)
        db.commit()
        return {
            "site_id": site.id,
            "team_id": team.id,
            "role_id": role.id,
            "tmpl_id": tmpl.id,
            "emp_id": emp.id,
            "schedule_id": sch.id,
            "assignment_id": assignment.id,
        }


@requires_live_db
def test_fk_hardening_audit_hash_survives_delete_and_blocks_tamper() -> None:
    org = _seed_org()
    admin_id = _create_user("admin@example.com", "admin")
    with OrmSession(get_engine()) as db:
        # Verify FKs exist on schedule_edit_audits.
        fks = db.execute(
            text(
                "SELECT kcu.column_name, ccu.table_name "
                "FROM information_schema.table_constraints tc "
                "JOIN information_schema.key_column_usage kcu "
                "  ON tc.constraint_name = kcu.constraint_name "
                " AND tc.table_schema = kcu.table_schema "
                "JOIN information_schema.constraint_column_usage ccu "
                "  ON ccu.constraint_name = tc.constraint_name "
                " AND ccu.table_schema = tc.table_schema "
                "WHERE tc.constraint_type='FOREIGN KEY' "
                "AND tc.table_schema='public' AND tc.table_name='schedule_edit_audits'"
            )
        ).all()
        fk_map = {str(r[0]): str(r[1]) for r in fks}
        for col in ("schedule_id", "site_id", "assignment_id", "actor_user_id"):
            assert col in fk_map, fk_map
        # Create audit entry and delete the assignment -> FK SET NULL must not break hash chain.
        row = record_schedule_edit_audit(
            db,
            schedule=db.get(Schedule, org["schedule_id"]),
            action="assignment.update",
            assignment_id=org["assignment_id"],
            edit_date=date.fromisoformat(FUTURE_WEEK),
            before={"locked": False},
            after={"locked": True},
            actor_user_id=admin_id,
            actor_role="admin",
            reason="test",
        )
        audit_id = row.id
        db.execute(
            text("DELETE FROM schedule_assignments WHERE id = :id"),
            {"id": org["assignment_id"]},
        )
        db.commit()
        assert verify_audit_chain(db)["valid"] is True
        row2 = db.get(ScheduleEditAudit, audit_id)
        assert row2 is not None and row2.assignment_id is None
        # Tampering with immutable content must be blocked.
        with pytest.raises(DBAPIError):
            db.execute(
                text("UPDATE schedule_edit_audits SET reason = 'tampered' WHERE id = :id"),
                {"id": audit_id},
            )
            db.commit()
        db.rollback()


@requires_live_db
def test_report_xlsx_direct_run_and_multi_site_analytics(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = _seed_org()
    admin_id = _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.get(
        "/api/v1/reports/coverage/export",
        params={
            "site_id": org["site_id"],
            "date_from": FUTURE_WEEK,
            "date_to": "2099-01-11",
            "format": "xlsx",
        },
    )
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    assert r.content.startswith(b"PK")
    r = client.get(
        "/api/v1/reports/coverage/export",
        params={
            "site_id": org["site_id"],
            "date_from": FUTURE_WEEK,
            "date_to": "2099-01-11",
            "format": "pdf",
        },
    )
    assert r.status_code == 400

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from libreschedule.config import get_settings

    get_settings.cache_clear()
    r = client.post(
        "/api/v1/reports/coverage/runs",
        params={
            "site_id": org["site_id"],
            "date_from": FUTURE_WEEK,
            "date_to": "2099-01-11",
            "format": "xlsx",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    assert r.json()["content_type"] == "text/csv; charset=utf-8"
    register_builtin_handlers()
    with OrmSession(get_engine()) as db:
        run = db.get(ReportRun, run_id)
        assert run is not None and run.job_id is not None
        job = db.get(Job, run.job_id)
        assert job is not None
        handler = get_handler("reports.export")
        assert handler is not None
        result = handler(JobContext(db=db, job=job, worker_id="test"), job)
        db.commit()
    assert result is not None and result["ok"] is True
    assert result["file_name"].endswith(".xlsx")
    with OrmSession(get_engine()) as db:
        run = db.get(ReportRun, run_id)
        assert run is not None and run.status == "succeeded"
        assert run.file_name is not None and run.file_name.endswith(".xlsx")
        assert "spreadsheetml" in run.content_type
        notif = db.scalar(
            select(Notification).where(
                Notification.user_id == admin_id, Notification.kind == "report_ready"
            )
        )
        assert notif is not None
    r = client.get(f"/api/v1/reports/runs/{run_id}/download")
    assert r.status_code == 200
    assert r.content.startswith(b"PK")

    r = client.get(
        "/api/v1/reports/analytics/overview",
        params={"date_from": FUTURE_WEEK, "date_to": "2099-01-11"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["totals"]["sites"] >= 1
    site_row = next(x for x in body["items"] if x["site_id"] == org["site_id"])
    assert site_row["assigned_shifts"] == 1
    assert site_row["scheduled_hours"] == 8.0
    assert site_row["fill_rate_pct"] == 100.0
    get_settings.cache_clear()


@requires_live_db
def test_automation_recipes_auto_publish_cleanup_and_reminders() -> None:
    # Draft current-week schedule with assignment for auto-publish.
    today = datetime.now(UTC).date()
    monday = today - timedelta(days=today.weekday())
    org = _seed_org(week=monday.isoformat(), published=False)
    _create_user("admin@example.com", "admin")
    admin_id = _create_user("automation@example.com", "admin")
    with OrmSession(get_engine()) as db:
        user = db.scalar(select(User).where(User.id == admin_id))
        assert user is not None
        user.employee_id = org["emp_id"]
        admin_user = db.scalar(select(User).where(User.email == "admin@example.com"))
        assert admin_user is not None
        # stale draft in past week created long ago
        old = Schedule(
            site_id=org["site_id"],
            week_start=date(2020, 1, 6),
            version=1,
            status=ScheduleStatus.DRAFT,
            created_at=datetime.now(UTC) - timedelta(days=60),
        )
        db.add(old)
        db.flush()
        job_auto = Job(
            kind="schedule.auto_publish",
            payload={"site_id": org["site_id"], "horizon_weeks": 2},
            status="running",
            created_by=admin_id,
        )
        job_cleanup = Job(
            kind="schedule.stale_draft_cleanup",
            payload={"older_than_days": 14},
            status="running",
            created_by=admin_id,
        )
        db.add_all([job_auto, job_cleanup])
        db.commit()
        auto_id, cleanup_id = job_auto.id, job_cleanup.id
        old_id = old.id

    register_builtin_handlers()
    with OrmSession(get_engine()) as db:
        auto_job = db.get(Job, auto_id)
        cleanup_job = db.get(Job, cleanup_id)
        assert auto_job is not None and cleanup_job is not None
        h1 = get_handler("schedule.auto_publish")
        h2 = get_handler("schedule.stale_draft_cleanup")
        assert h1 is not None and h2 is not None
        res1 = h1(JobContext(db=db, job=auto_job, worker_id="test"), auto_job)
        res2 = h2(JobContext(db=db, job=cleanup_job, worker_id="test"), cleanup_job)
        db.commit()
    assert res1 is not None and res1["published"] == 1
    assert res2 is not None and res2["deleted"] == 1
    with OrmSession(get_engine()) as db:
        sch = db.get(Schedule, org["schedule_id"])
        assert sch is not None and sch.status == ScheduleStatus.PUBLISHED
        assert db.get(Schedule, old_id) is None
        # update the assignment date to today so it falls inside the reminder window.
        today = datetime.now(UTC).date()
        assignment = db.get(ScheduleAssignment, org["assignment_id"])
        assert assignment is not None
        assignment.date = today
        db.commit()
        job_rem = Job(
            kind="schedule.shift_reminders",
            payload={"days_ahead": 1},
            status="running",
            created_by=admin_id,
        )
        db.add(job_rem)
        db.commit()
        h3 = get_handler("schedule.shift_reminders")
        assert h3 is not None
        res3 = h3(JobContext(db=db, job=job_rem, worker_id="test"), job_rem)
        db.commit()
        assert res3 is not None and res3["notified"] == 1
        row = db.scalar(
            select(Notification).where(
                Notification.user_id == admin_id, Notification.kind == "shift_reminder"
            )
        )
        assert row is not None


@requires_live_db
def test_compliance_permissions_settings_and_validation_employees(client: TestClient) -> None:
    _seed_org()
    admin_id = _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.get("/api/v1/admin/permissions/matrix")
    assert r.status_code == 200, r.text
    matrix = r.json()
    role_codes = {x["code"] for x in matrix["roles"]}
    assert {"admin", "manager", "analyst", "ess"} <= role_codes
    cells = {x["cell"]: x["roles"] for x in matrix["permissions"]}
    assert "admin" in cells["schedules.publish"] and "manager" not in cells["schedules.publish"]
    assert "admin" in cells["schedule_audit.rollback"]

    r = client.put(
        "/api/v1/settings/compliance",
        json={"value": {"audit_retention_days": 400, "legal_hold": True}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["value"]["legal_hold"] is True
    r = client.get("/api/v1/admin/compliance/pack")
    assert r.status_code == 200, r.text
    pack = r.json()
    assert pack["compliance"]["legal_hold"] is True
    assert pack["schedule_audit_chain"]["valid"] is True
    assert pack["counts"]["users"] >= 2
    assert "recent_audit" in pack

    # validation employee loader
    with OrmSession(get_engine()) as db:
        summary = apply_validation_data(db, count=12)
        db.commit()
        assert summary["count"] == 12
        emps = list(
            db.scalars(
                select(Employee).where(Employee.employee_number.like("SAMPLE-%")).order_by(Employee.id)
            ).all()
        )
        assert len(emps) == 12
        assert all(e.email and e.email.endswith("@openschedule.in") for e in emps)
        assert len({str(e.email).lower() for e in emps}) == 12
        assert all(e.first_name and e.last_name for e in emps)
        assert len({e.team_id for e in emps}) > 1
        for e in emps:
            skills = list(
                db.scalars(
                    select(EmployeeSkill).where(EmployeeSkill.employee_id == e.id)
                ).all()
            )
            assert len(skills) == 3

    # non-admin forbidden
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    assert client.get("/api/v1/admin/permissions/matrix").status_code == 403
    assert client.get("/api/v1/admin/compliance/pack").status_code == 403
    _ = admin_id
