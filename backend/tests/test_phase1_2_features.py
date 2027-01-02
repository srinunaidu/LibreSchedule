# SPDX-License-Identifier: Apache-2.0
"""Phase 1/2: manager scopes, approval publish, rules, editor bulk, audit rollback/hash, digests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext, get_handler, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    AvailabilityRule,
    Employee,
    EmploymentStatus,
    Job,
    JobRole,
    Notification,
    Schedule,
    ScheduleAssignment,
    ScheduleEditAudit,
    ScheduleStatus,
    ShiftBlock,
    ShiftTemplate,
    Site,
    Team,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
    User,
)
from libreschedule.models.availability import RuleKind
from libreschedule.models.time_off import PartialDay
from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

PASSWORD = "CorrectHorseBatteryStaple"
FUTURE_WEEK = "2099-01-05"  # Monday
NEXT_WEEK = "2099-01-12"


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
                    "TRUNCATE schedule_edit_audits, manager_scopes, notifications, "
                    "job_schedules, swap_requests, time_off_days, "
                    "time_off_requests, time_off_types, availability_overrides, "
                    "availability_rules, schedule_assignments, schedules, "
                    "shift_pattern_slots, shift_patterns, shift_templates, shift_blocks, "
                    "employees, job_roles, teams, sites, audit_log, user_tokens, sessions, "
                    "users RESTART IDENTITY CASCADE"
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
        return user.id


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _seed() -> dict[str, int]:
    with OrmSession(get_engine()) as db:
        s1 = Site(code="S1", name="Site 1", timezone="UTC")
        s2 = Site(code="S2", name="Site 2", timezone="UTC")
        db.add_all([s1, s2])
        db.flush()
        t1 = Team(site_id=s1.id, code="T1", name="Team 1")
        t2 = Team(site_id=s1.id, code="T2", name="Team 2")
        t3 = Team(site_id=s2.id, code="T3", name="Team 3")
        db.add_all([t1, t2, t3])
        role = JobRole(code="OPS", name="Operations")
        db.add(role)
        db.flush()
        block1 = ShiftBlock(
            site_id=s1.id, code="DAY", name="Day", window_start=time(6, 0), window_end=time(18, 0)
        )
        block2 = ShiftBlock(
            site_id=s2.id, code="DAY", name="Day", window_start=time(6, 0), window_end=time(18, 0)
        )
        db.add_all([block1, block2])
        db.flush()
        tmpl1 = ShiftTemplate(
            site_id=s1.id,
            shift_block_id=block1.id,
            code="D8",
            name="Day 8h",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=False,
        )
        tmpl2 = ShiftTemplate(
            site_id=s2.id,
            shift_block_id=block2.id,
            code="D8",
            name="Day 8h",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=False,
        )
        db.add_all([tmpl1, tmpl2])
        db.flush()

        def emp(num: str, site_id: int, team_id: int) -> Employee:
            return Employee(
                employee_number=num,
                first_name=num,
                last_name="Test",
                site_id=site_id,
                team_id=team_id,
                job_role_id=role.id,
                employment_status=EmploymentStatus.ACTIVE,
                contracted_hours_per_week=40,
                max_hours_per_week=40,
            )

        e1 = emp("E1", s1.id, t1.id)
        e2 = emp("E2", s1.id, t2.id)
        e3 = emp("E3", s2.id, t3.id)
        db.add_all([e1, e2, e3])
        db.commit()
        return {
            "site1": s1.id,
            "site2": s2.id,
            "team1": t1.id,
            "team2": t2.id,
            "team3": t3.id,
            "role": role.id,
            "tmpl1": tmpl1.id,
            "tmpl2": tmpl2.id,
            "e1": e1.id,
            "e2": e2.id,
            "e3": e3.id,
        }


def _create_schedule(client: TestClient, csrf: str, site_id: int, week: str) -> int:
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_manager_scopes_restrict_schedules_editor_and_employees(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    manager_id = _create_user("manager@example.com", "manager")
    _login(client, "admin@example.com")
    admin_csrf = _csrf(client)
    sid1 = _create_schedule(client, admin_csrf, org["site1"], FUTURE_WEEK)
    sid2 = _create_schedule(client, admin_csrf, org["site2"], FUTURE_WEEK)

    # scope admin APIs
    r = client.get(f"/api/v1/users/{manager_id}/scopes")
    assert r.status_code == 200 and r.json()["site_ids"] == []
    r = client.put(
        f"/api/v1/users/{manager_id}/scopes",
        json={"site_ids": [org["site1"]], "team_ids": []},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert r.status_code == 200 and r.json()["site_ids"] == [org["site1"]]
    r = client.put(
        f"/api/v1/users/{manager_id}/scopes",
        json={"site_ids": [999999], "team_ids": []},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert r.status_code == 422

    with TestClient(client.app) as mgr:
        _login(mgr, "manager@example.com")
        csrf = _csrf(mgr)
        r = mgr.get("/api/v1/schedules")
        assert r.status_code == 200
        assert {item["id"] for item in r.json()["items"]} == {sid1}
        assert mgr.get(f"/api/v1/schedules/{sid2}").status_code == 403
        assert mgr.get(f"/api/v1/schedule-editor/{sid2}").status_code == 403
        assert mgr.get(f"/api/v1/schedules/{sid1}").status_code == 200
        assert mgr.get(f"/api/v1/schedule-editor/{sid1}").status_code == 200
        r = mgr.post(
            "/api/v1/schedules",
            json={"site_id": org["site2"], "week_start": NEXT_WEEK},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 403
        # manager cannot manage scopes
        assert mgr.get(f"/api/v1/users/{manager_id}/scopes").status_code == 403

    # Team-only scope restricts employee editing within the site.
    with OrmSession(get_engine()) as db:
        from libreschedule.services.manager_scope import set_user_scopes

        set_user_scopes(db, user_id=manager_id, site_ids=[], team_ids=[org["team1"]])
        db.commit()
    with TestClient(client.app) as mgr:
        _login(mgr, "manager@example.com")
        csrf = _csrf(mgr)
        assert mgr.get(f"/api/v1/schedules/{sid1}").status_code == 200
        # employee in team1 allowed
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid1}/assignments",
            json={
                "employee_id": org["e1"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-05",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201, r.text
        # employee in team2 (same site, out of team scope) denied
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid1}/assignments",
            json={
                "employee_id": org["e2"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-06",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 403


@requires_live_db
def test_publish_approval_workflow_and_bulk_publish(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    _create_user("manager@example.com", "manager")
    emp_user = _create_user("ess@example.com", "ess", employee_id=org["e1"])
    _ = emp_user
    with TestClient(client.app) as mgr:
        _login(mgr, "manager@example.com")
        csrf = _csrf(mgr)
        sid = _create_schedule(mgr, csrf, org["site1"], FUTURE_WEEK)
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/assignments",
            json={
                "employee_id": org["e1"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-05",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201, r.text
        # manager cannot publish directly after approval workflow
        r = mgr.post(
            f"/api/v1/schedules/{sid}/publish",
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "mgr-pub-denied"},
        )
        assert r.status_code == 403
        # manager submits for approval
        r = mgr.post(
            f"/api/v1/schedules/{sid}/submit-approval",
            json={"note": "Ready for review"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "pending_approval"
        assert r.json()["approval_note"] == "Ready for review"
        # pending is read-only in editor
        r = mgr.get(f"/api/v1/schedule-editor/{sid}")
        assert r.status_code == 200 and r.json()["editable"] is False
        # manager cannot approve
        assert (
            mgr.post(
                f"/api/v1/schedules/{sid}/approve",
                json={"note": "ok"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 403
        )

    with TestClient(client.app) as admin:
        _login(admin, "admin@example.com")
        acsrf = _csrf(admin)
        r = admin.post(
            f"/api/v1/schedules/{sid}/approve",
            json={"note": "Approved by admin"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "published"
        assert r.json()["approval_note"] == "Approved by admin"
        # employee notification created
        with OrmSession(get_engine()) as db:
            rows = list(
                db.scalars(select(Notification).where(Notification.user_id == emp_user)).all()
            )
            assert any(n.kind == "schedule_published" for n in rows)
            actions = set(db.scalars(select(ScheduleEditAudit.action)).all())
            assert {"schedule.submit_approval", "schedule.approve"} <= actions

        # reject flow on second schedule
        sid2 = _create_schedule(admin, acsrf, org["site1"], NEXT_WEEK)
        assert (
            admin.post(
                f"/api/v1/schedules/{sid2}/submit-approval",
                json={"note": "review"},
                headers={"X-CSRF-Token": acsrf},
            ).status_code
            == 200
        )
        r = admin.post(
            f"/api/v1/schedules/{sid2}/reject-approval",
            json={"note": "Needs changes"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200 and r.json()["status"] == "draft"
        assert r.json()["approval_note"] == "Needs changes"

        # bulk publish: one draft, one pending, one missing
        sid3 = _create_schedule(admin, acsrf, org["site2"], FUTURE_WEEK)
        assert (
            admin.post(
                f"/api/v1/schedules/{sid3}/submit-approval",
                json={"note": "ok"},
                headers={"X-CSRF-Token": acsrf},
            ).status_code
            == 200
        )
        r = admin.post(
            "/api/v1/schedules/bulk-publish",
            json={"schedule_ids": [sid2, sid3, 999999]},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert {s["id"] for s in body["published"]} == {sid2, sid3}
        assert all(s["status"] == "published" for s in body["published"])
        assert body["failed"][0]["schedule_id"] == 999999


@requires_live_db
def test_availability_and_time_off_rules_block_editor_edits(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    _create_user("manager@example.com", "manager")
    # e1 unavailable on Mondays (weekday 1) all day
    with OrmSession(get_engine()) as db:
        db.add(AvailabilityRule(employee_id=org["e1"], weekday=1, kind=RuleKind.UNAVAILABLE))
        ttype = TimeOffType(code="VAC", name="Vacation")
        db.add(ttype)
        db.flush()
        # e2 approved full-day leave Tuesday 2099-01-06
        db.add(
            TimeOffRequest(
                employee_id=org["e2"],
                type_id=ttype.id,
                start_date=date(2099, 1, 6),
                end_date=date(2099, 1, 6),
                partial_day=PartialDay.FULL,
                status=TimeOffStatus.APPROVED,
            )
        )
        db.commit()

    with TestClient(client.app) as mgr:
        _login(mgr, "manager@example.com")
        csrf = _csrf(mgr)
        sid = _create_schedule(mgr, csrf, org["site1"], FUTURE_WEEK)
        # editor bootstrap exposes rules + leave
        r = mgr.get(f"/api/v1/schedule-editor/{sid}")
        assert r.status_code == 200
        assert any(x["employee_id"] == org["e1"] for x in r.json()["availability_rules"])
        assert any(x["employee_id"] == org["e2"] for x in r.json()["time_off"])

        # availability conflict via editor and legacy endpoint
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/assignments",
            json={
                "employee_id": org["e1"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-05",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409 and r.json()["code"] == "availability_conflict"
        r = mgr.post(
            f"/api/v1/schedules/{sid}/assignments",
            json={
                "employee_id": org["e1"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-05",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409 and r.json()["code"] == "availability_conflict"

        # time-off conflict
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/assignments",
            json={
                "employee_id": org["e2"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-06",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409 and r.json()["code"] == "time_off_conflict"

        # Wednesday is allowed for both
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/assignments",
            json={
                "employee_id": org["e1"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-07",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201, r.text


@requires_live_db
def test_editor_bulk_cells_copy_previous_week_and_audit_rollback(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    _create_user("manager@example.com", "manager")
    # Seed previous-week published schedule with Monday assignment.
    with OrmSession(get_engine()) as db:
        prev = Schedule(
            site_id=org["site1"],
            week_start=date(2099, 1, 5),
            version=1,
            status=ScheduleStatus.PUBLISHED,
            published_at=datetime.now(UTC),
        )
        db.add(prev)
        db.flush()
        db.add(
            ScheduleAssignment(
                schedule_id=prev.id,
                employee_id=org["e1"],
                shift_template_id=org["tmpl1"],
                date=date(2099, 1, 5),
                source="manual",
            )
        )
        db.commit()

    with TestClient(client.app) as mgr:
        _login(mgr, "manager@example.com")
        csrf = _csrf(mgr)
        sid = _create_schedule(mgr, csrf, org["site1"], NEXT_WEEK)

        # bulk cells assign two cells
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/bulk-cells",
            json={
                "action": "assign",
                "cells": [
                    {"employee_id": org["e1"], "date": "2099-01-12"},
                    {"employee_id": org["e2"], "date": "2099-01-12"},
                ],
                "shift_template_id": org["tmpl1"],
                "reason": "Bulk assign",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        assert r.json()["created"] == 2
        # unassign one selected cell
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/bulk-cells",
            json={
                "action": "unassign",
                "cells": [{"employee_id": org["e1"], "date": "2099-01-12"}],
                "reason": "Remove one",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        assert r.json()["deleted"] == 1

        # copy previous week into next week (Monday previous -> Monday next)
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/bulk",
            json={"action": "copy_previous_week", "replace": True, "reason": "Template week"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200, r.text
        assert r.json()["created"] == 1
        assert r.json()["deleted"] == 1

        # create/update/delete audit entries for rollback tests
        r = mgr.post(
            f"/api/v1/schedule-editor/{sid}/assignments",
            json={
                "employee_id": org["e2"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-13",
                "reason": "create for rollback",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201, r.text
        created_id = r.json()["id"]
        r = mgr.patch(
            f"/api/v1/schedule-editor/{sid}/assignments/{created_id}",
            json={"locked": True, "reason": "lock for rollback"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200

    with TestClient(client.app) as admin:
        _login(admin, "admin@example.com")
        acsrf = _csrf(admin)
        r = admin.get("/api/v1/admin/schedule-audit/verify")
        assert r.status_code == 200
        assert r.json()["valid"] is True
        assert r.json()["hashed_entries"] > 0

        def latest(action: str) -> dict[str, Any]:
            rr = admin.get(
                "/api/v1/admin/schedule-audit",
                params={"schedule_id": sid, "action": action},
            )
            assert rr.status_code == 200
            return cast(dict[str, Any], rr.json()["items"][0])

        # rollback update -> unlocks
        upd = latest("assignment.update")
        r = admin.post(
            f"/api/v1/admin/schedule-audit/{upd['id']}/rollback",
            json={"reason": "undo lock"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200, r.text
        with OrmSession(get_engine()) as db:
            row = db.get(ScheduleAssignment, created_id)
            assert row is not None and row.locked is False
        # rollback create -> deletes assignment
        cr = latest("assignment.create")
        r = admin.post(
            f"/api/v1/admin/schedule-audit/{cr['id']}/rollback",
            json={"reason": "undo create"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200, r.text
        with OrmSession(get_engine()) as db:
            assert db.get(ScheduleAssignment, created_id) is None

        # rollback delete -> recreate (create then delete first)
        r = admin.post(
            f"/api/v1/schedules/{sid}/assignments",
            json={
                "employee_id": org["e2"],
                "shift_template_id": org["tmpl1"],
                "date": "2099-01-14",
            },
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 201, r.text
        aid = r.json()["id"]
        assert (
            admin.delete(
                f"/api/v1/schedules/{sid}/assignments/{aid}",
                headers={"X-CSRF-Token": acsrf},
            ).status_code
            == 200
        )
        dele = latest("assignment.delete")
        r = admin.post(
            f"/api/v1/admin/schedule-audit/{dele['id']}/rollback",
            json={"reason": "restore deleted"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 200, r.text
        with OrmSession(get_engine()) as db:
            rows = list(
                db.scalars(
                    select(ScheduleAssignment).where(
                        ScheduleAssignment.schedule_id == sid,
                        ScheduleAssignment.date == date(2099, 1, 14),
                    )
                ).all()
            )
            assert len(rows) == 1 and rows[0].employee_id == org["e2"]

        # rollback bulk copy previous week -> restores previous target state
        cw = latest("bulk.copy_previous_week")
        r = admin.post(
            f"/api/v1/admin/schedule-audit/{cw['id']}/rollback",
            json={"reason": "undo copy week"},
            headers={"X-CSRF-Token": acsrf},
        )
        assert r.status_code == 409 or r.status_code == 200
        # chain stays valid after rollback entries
        r = admin.get("/api/v1/admin/schedule-audit/verify")
        assert r.json()["valid"] is True


@requires_live_db
def test_scheduled_audit_export_and_digest_job_handlers(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = _seed()
    admin_id = _create_user("admin@example.com", "admin")
    ess_id = _create_user("ess@example.com", "ess", employee_id=org["e1"])
    # published assignment for digest (within the next 7 days)
    upcoming = datetime.now(UTC).date() + timedelta(days=1)
    upcoming_week = upcoming - timedelta(days=upcoming.weekday())
    with OrmSession(get_engine()) as db:
        sched = Schedule(
            site_id=org["site1"],
            week_start=upcoming_week,
            version=1,
            status=ScheduleStatus.PUBLISHED,
            published_at=datetime.now(UTC),
        )
        db.add(sched)
        db.flush()
        db.add(
            ScheduleAssignment(
                schedule_id=sched.id,
                employee_id=org["e1"],
                shift_template_id=org["tmpl1"],
                date=upcoming,
                source="manual",
            )
        )
        job = Job(kind="notifications.digest", payload={"period": "daily"}, status="running")
        export_job = Job(
            kind="schedule_audit.export", payload={"retention_days": 7}, status="running"
        )
        db.add_all([job, export_job])
        db.commit()
        digest_job_id, export_job_id = job.id, export_job.id

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from libreschedule.config import get_settings

    get_settings.cache_clear()
    register_builtin_handlers()
    # Need a couple of audit rows for export.
    with OrmSession(get_engine()) as db:
        from libreschedule.services.schedule_audit import record_schedule_edit_audit

        record_schedule_edit_audit(
            db,
            schedule=None,
            schedule_id=1,
            site_id=org["site1"],
            week_start=date(2099, 1, 5),
            action="assignment.create",
            actor_user_id=admin_id,
            actor_role="admin",
            reason="seed",
        )
        db.commit()

        digest_row = db.get(Job, digest_job_id)
        export_row = db.get(Job, export_job_id)
        assert digest_row is not None and export_row is not None
        digest_handler = get_handler("notifications.digest")
        export_handler = get_handler("schedule_audit.export")
        assert digest_handler is not None and export_handler is not None
        digest_result = digest_handler(
            JobContext(db=db, job=digest_row, worker_id="test"), digest_row
        )
        export_result = export_handler(
            JobContext(db=db, job=export_row, worker_id="test"), export_row
        )
        db.commit()
        assert digest_result is not None and export_result is not None
        assert digest_result["users_notified"] >= 1
        assert digest_result["shifts_included"] >= 1
        assert export_result["rows"] >= 1
        out_path = tmp_path / "audit-exports" / export_result["filename"]
        assert out_path.is_file()
        assert "assignment.create" in out_path.read_text(encoding="utf-8")

    with OrmSession(get_engine()) as db:
        rows = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == ess_id,
                    Notification.kind == "digest_daily",
                )
            ).all()
        )
        assert len(rows) == 1
        payload = rows[0].payload
        assert payload is not None and payload.get("shifts")
    get_settings.cache_clear()
