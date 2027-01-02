# SPDX-License-Identifier: Apache-2.0
"""Admin center tests: jobs, user links/bulk, exports, announcements, runtime, sessions, restore."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext, enqueue_job, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    AuditLog,
    Employee,
    EmploymentStatus,
    Job,
    JobRole,
    Site,
    User,
)
from libreschedule.models import Session as SessionModel
from libreschedule.services.system_ops import run_restore_job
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
                    "TRUNCATE announcements, jobs, holidays, settings, employees, "
                    "job_roles, teams, sites, audit_log, user_tokens, sessions, users "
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


def _create_user(email: str, role: str, *, employee_id: int | None = None) -> int:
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


def _seed_org() -> tuple[int, int]:
    with OrmSession(get_engine()) as db:
        site = Site(code="MAIN", name="Main Site", timezone="UTC")
        db.add(site)
        db.flush()
        role = JobRole(code="OPS", name="Operations")
        db.add(role)
        db.flush()
        emp = Employee(
            employee_number="EMP-0001",
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            site_id=site.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add(emp)
        db.commit()
        return int(site.id), int(emp.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _make_backup_dir(root: Path, revision: str, backup_id: str = "20261230T120000Z") -> Path:
    bdir = root / backup_id
    bdir.mkdir(parents=True)
    (bdir / "db.dump").write_bytes(b"dump")
    (bdir / "uploads.tar.zst").write_bytes(b"uploads")
    manifest = {
        "backup_id": backup_id,
        "created_at": "2026-12-30T12:00:00Z",
        "app_version": "0.0.0+dev",
        "db_revision": revision,
        "row_counts": {"users": 1},
        "files": [
            {
                "name": "db.dump",
                "sha256": hashlib.sha256(b"dump").hexdigest(),
                "size_bytes": 4,
            },
            {
                "name": "uploads.tar.zst",
                "sha256": hashlib.sha256(b"uploads").hexdigest(),
                "size_bytes": 7,
            },
        ],
    }
    (bdir / "manifest.json").write_text(json.dumps(manifest))
    lines = []
    for name in ["db.dump", "uploads.tar.zst", "manifest.json"]:
        h = hashlib.sha256((bdir / name).read_bytes()).hexdigest()
        lines.append(f"{h}  {name}")
    (bdir / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    return bdir


def _current_revision() -> str:
    with get_engine().connect() as conn:
        return str(conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar())


def _audit_actions() -> list[str]:
    with OrmSession(get_engine()) as db:
        return list(db.scalars(select(AuditLog.action)).all())


@requires_live_db
def test_admin_center_rbac_for_non_admin(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")
    for email in ("analyst@example.com", "ess@example.com"):
        _login(client, email)
        for path in (
            "/api/v1/admin/overview",
            "/api/v1/admin/data-quality",
            "/api/v1/admin/jobs",
            "/api/v1/admin/announcements",
            "/api/v1/admin/runtime",
            "/api/v1/admin/sessions",
            "/api/v1/admin/exports/holidays",
        ):
            assert client.get(path).status_code == 403, (email, path)
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})


@requires_live_db
def test_admin_jobs_retry_cancel_and_audit(client: TestClient) -> None:
    register_builtin_handlers()
    admin_id = _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    with OrmSession(get_engine()) as db:
        failed = Job(
            kind="test.sleep",
            payload={},
            status="failed",
            attempts=3,
            max_attempts=3,
            error="boom",
            finished_at=datetime.now(UTC),
            created_by=admin_id,
        )
        queued = Job(kind="test.sleep", payload={}, status="queued", created_by=admin_id)
        db.add_all([failed, queued])
        db.commit()
        failed_id, queued_id = failed.id, queued.id

    r = client.get("/api/v1/admin/jobs?status=failed")
    assert r.status_code == 200, r.text
    assert any(item["id"] == failed_id for item in r.json()["items"])

    r = client.post(f"/api/v1/admin/jobs/{failed_id}/retry", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "queued" and body["attempts"] == 0 and body["error"] is None

    r = client.post(f"/api/v1/admin/jobs/{queued_id}/cancel", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"

    r = client.post(f"/api/v1/admin/jobs/{queued_id}/retry", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "queued"
    # retry of a succeeded job is an invalid transition
    with OrmSession(get_engine()) as db:
        succeeded = db.get(Job, queued_id)
        assert succeeded is not None
        succeeded.status = "succeeded"
        db.commit()
    r = client.post(f"/api/v1/admin/jobs/{queued_id}/retry", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409
    actions = _audit_actions()
    assert "job.retry" in actions and "job.cancel" in actions


@requires_live_db
def test_user_employee_link_and_bulk_actions(client: TestClient) -> None:
    _site_id, employee_id = _seed_org()
    admin_id = _create_user("admin@example.com", "admin")
    target_id = _create_user("target@example.com", "analyst")
    other_id = _create_user("other@example.com", "ess")
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    r = client.patch(
        f"/api/v1/users/{target_id}",
        json={"employee_id": employee_id},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert r.json()["employee_id"] == employee_id

    r = client.patch(
        f"/api/v1/users/{other_id}",
        json={"employee_id": employee_id},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409

    r = client.patch(
        f"/api/v1/users/{other_id}",
        json={"employee_id": 999999},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    r = client.patch(
        f"/api/v1/users/{target_id}",
        json={"employee_id": None},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200 and r.json()["employee_id"] is None

    # bulk role change
    r = client.post(
        "/api/v1/users/bulk-actions",
        json={"user_ids": [target_id, other_id], "action": "set_role", "role_code": "analyst"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    assert all(item["ok"] for item in r.json()["results"])
    with OrmSession(get_engine()) as db:
        other = db.get(User, other_id)
        assert other is not None and other.role_code == "analyst"

    # bulk deactivate; cannot deactivate the last active admin
    r = client.post(
        "/api/v1/users/bulk-actions",
        json={"user_ids": [admin_id, target_id], "action": "deactivate"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    results = {item["user_id"]: item for item in r.json()["results"]}
    assert results[admin_id]["ok"] is False and results[admin_id]["error"] == "last_admin"
    assert results[target_id]["ok"] is True
    with OrmSession(get_engine()) as db:
        admin = db.get(User, admin_id)
        target = db.get(User, target_id)
        assert admin is not None and admin.active is True
        assert target is not None and target.active is False


@requires_live_db
def test_exports_csv_xlsx_and_audit(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _seed_org()
    _login(client, "admin@example.com")
    r = client.get("/api/v1/admin/exports/employees?format=csv")
    assert r.status_code == 200, r.text
    assert "text/csv" in r.headers["content-type"]
    assert "employee_number" in r.text and "EMP-0001" in r.text
    r = client.get("/api/v1/admin/exports/employees?format=xlsx")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"PK")
    assert client.get("/api/v1/admin/exports/unknown").status_code == 404
    assert "export.download" in _audit_actions()

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    assert client.get("/api/v1/admin/exports/employees").status_code == 403


@requires_live_db
def test_announcements_crud_visibility_and_me(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.post(
        "/api/v1/admin/announcements",
        json={"title": "All hands", "body": "Town hall at 3pm", "severity": "info"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    ann_id = r.json()["id"]

    r = client.post(
        "/api/v1/admin/announcements",
        json={
            "title": "Analysts only",
            "body": "Analyst notice",
            "severity": "warning",
            "audience_role": "analyst",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text
    analyst_ann_id = r.json()["id"]

    r = client.post(
        "/api/v1/admin/announcements",
        json={"title": "Bad", "body": "Bad", "site_id": 999999},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    r = client.get("/api/v1/me/announcements")
    assert r.status_code == 200, r.text
    ids = {item["id"] for item in r.json()}
    assert ann_id in ids and analyst_ann_id not in ids

    r = client.patch(
        f"/api/v1/admin/announcements/{ann_id}",
        json={"title": "Updated title", "severity": "critical"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200 and r.json()["title"] == "Updated title"

    # analyst sees role-targeted announcement, cannot manage announcements
    with TestClient(client.app) as analyst_client:
        _create_user("analyst@example.com", "analyst")
        _login(analyst_client, "analyst@example.com")
        r = analyst_client.get("/api/v1/me/announcements")
        assert r.status_code == 200
        assert {item["id"] for item in r.json()} == {ann_id, analyst_ann_id}
        assert analyst_client.get("/api/v1/admin/announcements").status_code == 403
        assert (
            analyst_client.post(
                "/api/v1/admin/announcements",
                json={"title": "No", "body": "No"},
                headers={"X-CSRF-Token": _csrf(analyst_client)},
            ).status_code
            == 403
        )

    r = client.post(f"/api/v1/admin/announcements/{ann_id}/archive", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["archived_at"] is not None
    r = client.get("/api/v1/me/announcements")
    assert ann_id not in {item["id"] for item in r.json()}
    assert client.get("/api/v1/admin/announcements?include_archived=true").json()["total"] == 2
    actions = _audit_actions()
    assert "announcement.create" in actions and "announcement.update" in actions
    assert "announcement.archive" in actions


@requires_live_db
def test_runtime_controls_maintenance_and_feature_flags(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.get("/api/v1/admin/runtime")
    assert r.status_code == 200 and r.json()["maintenance_mode"] is False

    # invalid payload rejected
    r = client.put(
        "/api/v1/admin/runtime",
        json={"value": {"maintenance_mode": False, "unknown_flag": True}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422

    value = {
        "maintenance_mode": True,
        "maintenance_message": "Upgrading",
        "imports_enabled": False,
        "portal_updates_enabled": False,
        "swaps_enabled": False,
        "reports_export_enabled": False,
    }
    r = client.put("/api/v1/admin/runtime", json={"value": value}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text

    # admin remains allowed during maintenance
    assert client.get("/api/v1/admin/overview").status_code == 200

    with TestClient(client.app) as analyst_client:
        _login(analyst_client, "analyst@example.com")
        r = analyst_client.get("/api/v1/auth/me")
        assert r.status_code == 503
        assert r.json()["code"] == "maintenance_mode"

        # Even after maintenance is lifted, feature flags stay enforced for admins.
        r = client.put(
            "/api/v1/admin/runtime",
            json={"value": {**value, "maintenance_mode": False}},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        r = analyst_client.get("/api/v1/auth/me")
        assert r.status_code == 200

        r = client.post(
            "/api/v1/imports/uploads",
            files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409 and r.json()["code"] == "feature_disabled"

        r = client.get(
            "/api/v1/reports/coverage/export?site_id=1&date_from=2027-01-01&date_to=2027-01-07"
        )
        assert r.status_code == 409 and r.json()["code"] == "feature_disabled"

        r = client.post(
            "/api/v1/me/swap-requests",
            json={"requester_assignment_id": 1, "kind": "swap"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409 and r.json()["code"] == "feature_disabled"

    actions = _audit_actions()
    assert "runtime.update" in actions


@requires_live_db
def test_sessions_unlock_and_overview(client: TestClient) -> None:
    admin_id = _create_user("admin@example.com", "admin")
    analyst_id = _create_user("analyst@example.com", "analyst")
    _login(client, "admin@example.com")

    r = client.get("/api/v1/admin/overview")
    assert r.status_code == 200, r.text
    assert set(r.json()) >= {"users_active", "employees", "failed_jobs", "queued_jobs"}
    r = client.get("/api/v1/admin/data-quality")
    assert r.status_code == 200, r.text
    assert "employees_without_team" in r.json()

    with TestClient(client.app) as second:
        _login(second, "analyst@example.com")
        assert second.get("/api/v1/auth/me").status_code == 200

        r = client.get(f"/api/v1/admin/sessions?user_id={analyst_id}&active_only=true")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert len(items) >= 1
        session_id = items[0]["id"]
        flat = json.dumps(r.json()).lower()
        assert "token" not in flat and "hash" not in flat and "csrf" not in flat

        r = client.post(
            f"/api/v1/admin/sessions/{session_id}/revoke",
            headers={"X-CSRF-Token": _csrf(client)},
        )
        assert r.status_code == 200 and r.json()["revoked"] is True
        assert second.get("/api/v1/auth/me").status_code == 401

    with OrmSession(get_engine()) as db:
        user = db.get(User, analyst_id)
        assert user is not None
        user.failed_login_attempts = 5
        user.locked_until = datetime.now(UTC) + timedelta(minutes=15)
        db.commit()
    r = client.post(
        f"/api/v1/admin/users/{analyst_id}/unlock",
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 200 and r.json()["unlocked"] is True
    with OrmSession(get_engine()) as db:
        user = db.get(User, analyst_id)
        assert user is not None
        assert user.failed_login_attempts == 0 and user.locked_until is None

    r = client.post(
        f"/api/v1/admin/users/{admin_id}/revoke-sessions",
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert r.status_code == 200 and r.json()["revoked"] >= 1
    assert client.get("/api/v1/auth/me").status_code == 401


@requires_live_db
def test_sessions_list_does_not_leak_hashes(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")
    r = client.get("/api/v1/admin/sessions?active_only=false")
    assert r.status_code == 200
    flat = json.dumps(r.json())
    assert "token_hash" not in flat and "csrf_token_hash" not in flat
    with OrmSession(get_engine()) as db:
        assert db.scalar(select(SessionModel.id)) is not None


@requires_live_db
def test_backup_restore_workflow_guards_and_enqueue(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    revision = _current_revision()
    backup_id = "20261230T120000Z"
    bdir = _make_backup_dir(tmp_path, revision, backup_id)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    r = client.get(f"/api/v1/backups/{backup_id}/verify")
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True

    r = client.get(f"/api/v1/backups/{backup_id}/restore-preview")
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["can_restore"] is False
    assert preview["compatibility"]["revision_matches"] is True
    assert preview["current"]["maintenance_mode"] is False

    payload = {
        "confirm_backup_id": backup_id,
        "confirm_phrase": f"RESTORE {backup_id}",
        "acknowledge_data_loss": True,
    }
    r = client.post(
        f"/api/v1/backups/{backup_id}/restore",
        json={**payload, "confirm_phrase": "yes"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/backups/{backup_id}/restore",
        json={**payload, "acknowledge_data_loss": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/backups/{backup_id}/restore",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "maintenance_required"

    r = client.put(
        "/api/v1/admin/runtime",
        json={"value": {"maintenance_mode": True}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/backups/{backup_id}/restore-preview")
    assert r.json()["can_restore"] is True

    r = client.post(
        f"/api/v1/backups/{backup_id}/restore",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["kind"] == "backup_restore" and job["status"] == "queued"
    assert "backup.restore.requested" in _audit_actions()

    r = client.post(
        f"/api/v1/backups/{backup_id}/restore",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 409 and r.json()["code"] == "conflict"

    # tampered backup is refused at verification
    (bdir / "db.dump").write_bytes(b"tampered")
    r = client.get(f"/api/v1/backups/{backup_id}/verify")
    assert r.status_code == 200 and r.json()["verified"] is False
    r = client.get(f"/api/v1/backups/{backup_id}/restore-preview")
    assert r.json()["can_restore"] is False

    # analyst cannot verify/preview/restore (Admin-only backups.read/backups.restore)
    r = client.put(
        "/api/v1/admin/runtime",
        json={"value": {"maintenance_mode": False}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    assert client.get(f"/api/v1/backups/{backup_id}/verify").status_code == 403
    assert (
        client.post(
            f"/api/v1/backups/{backup_id}/restore",
            json=payload,
            headers={"X-CSRF-Token": _csrf(client)},
        ).status_code
        == 403
    )
    get_settings.cache_clear()


@requires_live_db
def test_backup_restore_job_handler_runs_verified_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _current_revision()
    backup_id = "20261230T120000Z"
    bdir = _make_backup_dir(tmp_path, revision, backup_id)
    from libreschedule.services import system_ops

    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="restore: ok\n", stderr="")

    monkeypatch.setattr("libreschedule.services.system_ops.subprocess.run", fake_run)
    monkeypatch.setattr(
        system_ops,
        "_deploy_script",
        lambda name: Path(__file__).resolve().parents[2] / "deploy" / name,
    )
    admin_id = _create_user("admin@example.com", "admin")
    register_builtin_handlers()
    with OrmSession(get_engine()) as db:
        job = enqueue_job(
            db,
            kind="backup_restore",
            payload={"backup_id": backup_id, "backup_dir": str(tmp_path)},
            scope_key="backup:restore",
            created_by=admin_id,
            max_attempts=1,
        )
        db.commit()
        job_id = job.id
        ctx = JobContext(db=db, job=job, worker_id="test")
        result = run_restore_job(ctx, job)
    assert result["ok"] is True and result["restored"] is True and result["backup_id"] == backup_id
    assert len(calls) == 1
    cmd = calls[0]
    assert cmd[0] == "bash" and str(cmd[1]).endswith("restore.sh")
    assert "--force" in cmd and "--confirm-restore" in cmd
    assert cmd[cmd.index("--confirm-restore") + 1] == str(bdir.resolve())
    with OrmSession(get_engine()) as db:
        assert db.get(Job, job_id) is not None
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "backup.restore"))
        assert audit is not None
        assert audit.after is not None and audit.after["backup_id"] == backup_id
