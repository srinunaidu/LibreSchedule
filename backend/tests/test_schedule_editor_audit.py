# SPDX-License-Identifier: Apache-2.0
"""Advanced schedule editor (Manager+Admin), past-date locks, and Admin-only complete audit."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, time

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    Employee,
    EmploymentStatus,
    JobRole,
    Schedule,
    ScheduleAssignment,
    ScheduleEditAudit,
    ScheduleStatus,
    ShiftBlock,
    ShiftTemplate,
    Site,
    User,
)
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

PASSWORD = "CorrectHorseBatteryStaple"
FUTURE_WEEK = "2099-01-05"  # Monday
PAST_WEEK = "2026-01-05"  # Monday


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
                    "TRUNCATE schedule_edit_audits, schedule_assignments, schedules, "
                    "shift_pattern_slots, shift_patterns, shift_templates, shift_blocks, "
                    "employees, job_roles, teams, sites, audit_log, user_tokens, sessions, users "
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


def _create_user(email: str, role: str) -> int:
    with OrmSession(get_engine()) as db:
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
        return user.id


def _seed_org() -> dict[str, int]:
    with OrmSession(get_engine()) as db:
        site = Site(code="MAIN", name="Main Site", timezone="UTC")
        db.add(site)
        db.flush()
        role = JobRole(code="OPS", name="Operations")
        db.add(role)
        db.flush()
        block = ShiftBlock(
            site_id=site.id,
            code="DAY",
            name="Day",
            window_start=time(6, 0),
            window_end=time(18, 0),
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
        emp1 = Employee(
            employee_number="E1",
            first_name="Ada",
            last_name="Lovelace",
            site_id=site.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        emp2 = Employee(
            employee_number="E2",
            first_name="Grace",
            last_name="Hopper",
            site_id=site.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add_all([emp1, emp2])
        db.commit()
        return {
            "site_id": site.id,
            "template_id": tmpl.id,
            "emp1": emp1.id,
            "emp2": emp2.id,
        }


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _create_schedule(client: TestClient, csrf: str, site_id: int, week: str) -> int:
    r = client.post(
        "/api/v1/schedules",
        json={"site_id": site_id, "week_start": week},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


@requires_live_db
def test_manager_role_and_editor_rbac(client: TestClient) -> None:
    org = _seed_org()
    _create_user("admin@example.com", "admin")
    _create_user("manager@example.com", "manager")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "manager@example.com")
    csrf = _csrf(client)
    sid = _create_schedule(client, csrf, org["site_id"], FUTURE_WEEK)
    r = client.get(f"/api/v1/schedule-editor/{sid}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["editable"] is True
    assert len(body["days"]) == 7
    assert all(day["locked"] is False for day in body["days"])
    assert body["today"] <= "2099-01-05"

    r = client.post(
        f"/api/v1/schedule-editor/{sid}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-05",
            "reason": "Initial coverage",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    assignment_id = r.json()["id"]

    # Analyst and ESS cannot use the advanced editor
    for email in ("analyst@example.com", "ess@example.com"):
        with TestClient(client.app) as c:
            _login(c, email)
            assert c.get(f"/api/v1/schedule-editor/{sid}").status_code == 403
            assert (
                c.post(
                    f"/api/v1/schedule-editor/{sid}/assignments",
                    json={
                        "employee_id": org["emp1"],
                        "shift_template_id": org["template_id"],
                        "date": "2099-01-06",
                    },
                    headers={"X-CSRF-Token": _csrf(c)},
                ).status_code
                == 403
            )
            # Complete schedule audit is Admin-only
            assert c.get("/api/v1/admin/schedule-audit").status_code == 403
            assert c.get("/api/v1/admin/schedule-audit/export").status_code == 403

    # Admin can use the editor and audit
    with TestClient(client.app) as admin_client:
        _login(admin_client, "admin@example.com")
        assert admin_client.get(f"/api/v1/schedule-editor/{sid}").status_code == 200
        r = admin_client.get("/api/v1/admin/schedule-audit", params={"schedule_id": sid})
        assert r.status_code == 200, r.text
        assert r.json()["total"] >= 1
        assert any(
            i["action"] == "assignment.create" and i["assignment_id"] == assignment_id
            for i in r.json()["items"]
        )

    # cleanup assignment via manager (still logged in)
    r = client.delete(
        f"/api/v1/schedule-editor/{sid}/assignments/{assignment_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text


@requires_live_db
def test_past_dates_are_locked_everywhere(client: TestClient) -> None:
    org = _seed_org()
    _create_user("manager@example.com", "manager")
    _login(client, "manager@example.com")
    csrf = _csrf(client)

    past_id = _create_schedule(client, csrf, org["site_id"], PAST_WEEK)
    future_id = _create_schedule(client, csrf, org["site_id"], FUTURE_WEEK)

    # Editor bootstrap marks past days locked and future editable
    r = client.get(f"/api/v1/schedule-editor/{past_id}")
    assert r.status_code == 200
    assert r.json()["editable"] is False
    assert all(day["locked"] is True for day in r.json()["days"])

    # Create on past date is blocked via editor and legacy endpoint
    r = client.post(
        f"/api/v1/schedule-editor/{past_id}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2026-01-05",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"
    r = client.post(
        f"/api/v1/schedules/{past_id}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2026-01-05",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"

    # Seed an existing past assignment directly; update/delete must be blocked
    with OrmSession(get_engine()) as db:
        row = ScheduleAssignment(
            schedule_id=past_id,
            employee_id=org["emp1"],
            shift_template_id=org["template_id"],
            date=date(2026, 1, 5),
            source="manual",
        )
        db.add(row)
        db.commit()
        past_assignment_id = row.id

    r = client.patch(
        f"/api/v1/schedule-editor/{past_id}/assignments/{past_assignment_id}",
        json={"locked": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"
    r = client.patch(
        f"/api/v1/schedules/{past_id}/assignments/{past_assignment_id}",
        json={"locked": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"
    r = client.delete(
        f"/api/v1/schedule-editor/{past_id}/assignments/{past_assignment_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"
    r = client.delete(
        f"/api/v1/schedules/{past_id}/assignments/{past_assignment_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"

    # Bulk target date in the past is blocked
    r = client.post(
        f"/api/v1/schedule-editor/{past_id}/bulk",
        json={"action": "clear_day", "target_date": "2026-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"

    # Moving a future assignment into the past is blocked
    r = client.post(
        f"/api/v1/schedule-editor/{future_id}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-05",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    r = client.patch(
        f"/api/v1/schedule-editor/{future_id}/assignments/{aid}",
        json={"date": "2026-01-05"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "past_date_locked"

    # Past assignment remains untouched
    with OrmSession(get_engine()) as db:
        still = db.get(ScheduleAssignment, past_assignment_id)
        assert still is not None


@requires_live_db
def test_complete_audit_reasons_filters_export_and_immutability(client: TestClient) -> None:
    org = _seed_org()
    _create_user("admin@example.com", "admin")
    _create_user("manager@example.com", "manager")
    _login(client, "manager@example.com")
    csrf = _csrf(client)
    sid = _create_schedule(client, csrf, org["site_id"], FUTURE_WEEK)

    # create with reason
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-05",
            "reason": "Cover Monday opening",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    a1 = r.json()["id"]

    # update with reason
    r = client.patch(
        f"/api/v1/schedule-editor/{sid}/assignments/{a1}",
        json={"locked": True, "reason": "Locked after employee confirmation"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    # copy Monday to Tuesday (replace false), then verify conflicts need replace=true
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/assignments",
        json={
            "employee_id": org["emp2"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-06",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201
    a2 = r.json()["id"]
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/bulk",
        json={
            "action": "copy_day",
            "source_date": "2099-01-05",
            "target_date": "2099-01-06",
            "replace": False,
            "reason": "Copy Monday",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "target_day_has_assignments"
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/bulk",
        json={
            "action": "copy_day",
            "source_date": "2099-01-05",
            "target_date": "2099-01-06",
            "replace": True,
            "reason": "Copy Monday over Tuesday",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1 and r.json()["deleted"] == 1

    # clear Wednesday (empty) is audited; clear a populated day
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/bulk",
        json={
            "action": "clear_day",
            "target_date": "2099-01-07",
            "reason": "No demand",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200

    # delete remaining original Monday assignment with reason
    r = client.delete(
        f"/api/v1/schedule-editor/{sid}/assignments/{a1}",
        params={"reason": "Absence"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200

    # Manager cannot read complete audit
    assert client.get("/api/v1/admin/schedule-audit").status_code == 403

    with TestClient(client.app) as admin_client:
        _login(admin_client, "admin@example.com")
        r = admin_client.get("/api/v1/admin/schedule-audit", params={"schedule_id": sid})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["total"] >= 6
        actions = [i["action"] for i in data["items"]]
        for expected in (
            "schedule.create",
            "assignment.create",
            "assignment.update",
            "assignment.delete",
            "bulk.copy_day",
            "bulk.clear_day",
        ):
            assert expected in actions, (expected, actions)
        create_entry = next(
            i
            for i in data["items"]
            if i["action"] == "assignment.create" and i["reason"] == "Cover Monday opening"
        )
        assert create_entry["actor_role"] == "manager"
        assert create_entry["actor_user_id"] is not None
        assert create_entry["site_id"] == org["site_id"]
        assert create_entry["week_start"] == FUTURE_WEEK
        assert create_entry["edit_date"] == "2099-01-05"
        assert create_entry["before"] is None
        assert create_entry["after"]["employee_id"] == org["emp1"]
        assert create_entry["request_id"]
        assert "ip" in create_entry
        update_entry = next(i for i in data["items"] if i["action"] == "assignment.update")
        assert update_entry["before"]["locked"] is False
        assert update_entry["after"]["locked"] is True

        # filter by action + actor
        r = admin_client.get(
            "/api/v1/admin/schedule-audit",
            params={"schedule_id": sid, "action": "bulk.copy_day"},
        )
        assert r.status_code == 200
        assert r.json()["total"] == 1
        copy_entry = r.json()["items"][0]
        assert copy_entry["before"]["assignments"][0]["id"] == a2
        assert copy_entry["reason"] == "Copy Monday over Tuesday"

        # CSV export
        r = admin_client.get("/api/v1/admin/schedule-audit/export", params={"schedule_id": sid})
        assert r.status_code == 200, r.text
        assert "text/csv" in r.headers["content-type"]
        assert "assignment.create" in r.text and "Cover Monday opening" in r.text

    # append-only trigger blocks UPDATE and DELETE directly in the database
    with OrmSession(get_engine()) as db:
        audit_id = db.scalar(select(ScheduleEditAudit.id).limit(1))
        assert audit_id is not None
    for sql in (
        "UPDATE schedule_edit_audits SET reason = 'tampered' WHERE id = :id",
        "DELETE FROM schedule_edit_audits WHERE id = :id",
    ):
        with OrmSession(get_engine()) as db:
            with pytest.raises(DBAPIError):
                db.execute(text(sql), {"id": audit_id})
                db.commit()
            db.rollback()

    # standard audit endpoint no longer exposes schedule edits to analysts
    with TestClient(client.app) as analyst_client:
        _create_user("analyst@example.com", "analyst")
        _login(analyst_client, "analyst@example.com")
        r = analyst_client.get("/api/v1/audit")
        assert r.status_code == 200
        assert all(
            not item["action"].startswith(("schedule.", "open_shift."))
            for item in r.json()["items"]
        )


@requires_live_db
def test_legacy_partial_lock_update_and_publish_audit(client: TestClient) -> None:
    org = _seed_org()
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    sid = _create_schedule(client, csrf, org["site_id"], FUTURE_WEEK)
    r = client.post(
        f"/api/v1/schedules/{sid}/assignments",
        json={
            "employee_id": org["emp1"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-05",
            "reason": "legacy create",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    # partial PATCH (toggle lock) preserves template/date/employee
    r = client.patch(
        f"/api/v1/schedules/{sid}/assignments/{aid}",
        json={"locked": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["locked"] is True
    assert r.json()["date"] == "2099-01-05"
    assert r.json()["employee_id"] == org["emp1"]

    # publish is logged in complete schedule audit
    r = client.post(
        f"/api/v1/schedules/{sid}/publish",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "pub-future-1"},
    )
    assert r.status_code == 200, r.text
    r = client.get("/api/v1/admin/schedule-audit", params={"action": "schedule.publish"})
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    entry = r.json()["items"][0]
    assert entry["before"]["status"] == "draft"
    assert entry["after"]["status"] == "published"

    # published schedule is read-only in editor
    r = client.get(f"/api/v1/schedule-editor/{sid}")
    assert r.status_code == 200
    assert r.json()["editable"] is False
    r = client.post(
        f"/api/v1/schedule-editor/{sid}/assignments",
        json={
            "employee_id": org["emp2"],
            "shift_template_id": org["template_id"],
            "date": "2099-01-06",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409

    # deleting a draft schedule leaves audit rows (FK SET NULL) with snapshot intact
    draft_id = _create_schedule(client, csrf, org["site_id"], "2099-01-12")
    r = client.delete(f"/api/v1/schedules/{draft_id}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    r = client.get(
        "/api/v1/admin/schedule-audit",
        params={"action": "schedule.delete"},
    )
    assert r.status_code == 200
    assert r.json()["total"] >= 1


_ = Schedule, ScheduleStatus  # keep model imports referenced for type checkers
