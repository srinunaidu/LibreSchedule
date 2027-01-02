# SPDX-License-Identifier: Apache-2.0
"""B11 ops admin tests: system status, update check, backups, audit scoping/RBAC."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.services.backups import describe_backup, list_backups, resolve_download_path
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
                    "TRUNCATE jobs, holidays, settings, "
                    "shift_pattern_slots, shift_patterns, shift_templates, "
                    "shift_blocks, teams, skills, job_roles, sites, "
                    "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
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
        return user.id


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _make_backup_dir(root: Path, backup_id: str = "20261230T120000Z") -> Path:
    bdir = root / backup_id
    bdir.mkdir(parents=True)
    (bdir / "db.dump").write_bytes(b"dump")
    (bdir / "uploads.tar.zst").write_bytes(b"uploads")
    manifest = {
        "backup_id": backup_id,
        "created_at": "2026-12-30T12:00:00Z",
        "app_version": "0.0.0+dev",
        "db_revision": "0010_time_off",
        "row_counts": {"users": 1},
        "files": [
            {
                "name": "db.dump",
                "sha256": __import__("hashlib").sha256(b"dump").hexdigest(),
                "size_bytes": 4,
            },
            {
                "name": "uploads.tar.zst",
                "sha256": __import__("hashlib").sha256(b"uploads").hexdigest(),
                "size_bytes": 7,
            },
        ],
    }
    (bdir / "manifest.json").write_text(json.dumps(manifest))
    import hashlib

    lines = []
    for name in ["db.dump", "uploads.tar.zst", "manifest.json"]:
        h = hashlib.sha256((bdir / name).read_bytes()).hexdigest()
        lines.append(f"{h}  {name}")
    (bdir / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    return bdir


def test_backup_manifest_listing_and_checksum(tmp_path: Path) -> None:
    _make_backup_dir(tmp_path, "20261230T120000Z")
    items = list_backups(tmp_path)
    assert len(items) == 1
    item = items[0]
    assert item["id"] == "20261230T120000Z"
    assert item["checksum_status"] == "verified"
    assert item["db_revision"] == "0010_time_off"
    assert any(f["name"] == "db.dump" for f in item["files"])


def test_backup_download_path_traversal_rejected(tmp_path: Path) -> None:
    _make_backup_dir(tmp_path, "20261230T120000Z")
    from libreschedule.errors import ProblemError

    with pytest.raises(ProblemError):
        resolve_download_path(tmp_path, "../x", "db.dump")
    with pytest.raises(ProblemError):
        resolve_download_path(tmp_path, "20261230T120000Z", "evil.txt")


def test_backup_checksum_detects_tamper(tmp_path: Path) -> None:
    bdir = _make_backup_dir(tmp_path, "20261230T120000Z")
    (bdir / "db.dump").write_bytes(b"tampered")
    desc = describe_backup(tmp_path, "20261230T120000Z")
    assert desc["checksum_status"] == "invalid"


@requires_live_db
def test_system_status_rbac_and_shape_no_secrets(client: TestClient) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    _login(client, "admin@example.com")
    r = client.get("/api/v1/system/status")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "version" in body
    assert "db" in body and "reachable" in body["db"]
    assert "worker" in body and "healthy" in body["worker"]
    assert "queue" in body and "queued" in body["queue"]
    assert "update_check" in body
    # no secrets
    dump = json.dumps(body).lower()
    assert "password" not in dump
    assert "database_url" not in dump
    assert "secret" not in dump
    assert "token" not in dump

    # analyst can read
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    r = client.get("/api/v1/system/status")
    assert r.status_code == 200

    # ESS forbidden
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    r = client.get("/api/v1/system/status")
    assert r.status_code == 403


@requires_live_db
def test_update_check_disabled_no_outbound_and_rbac(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")

    # disable via env
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "false")
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    called = {"n": 0}

    def _boom(*_args: object, **_kwargs: object) -> None:
        called["n"] += 1
        raise AssertionError("outbound call must not happen when disabled")

    monkeypatch.setattr("libreschedule.services.system_ops.urlopen", _boom)

    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.post("/api/v1/system/update-check", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["kind"] == "update_check"
    assert job["status"] == "queued"

    # run the queued job (handler must not make outbound call when disabled)
    from libreschedule.core.jobs import claim_next_job, register_builtin_handlers
    from libreschedule.db import get_engine
    from libreschedule.worker.runner import Worker
    from sqlalchemy.orm import Session as OrmSession

    register_builtin_handlers()
    engine = get_engine()
    worker = Worker(
        worker_id="test-worker",
        poll_seconds=0.1,
        heartbeat_seconds=1.0,
        stale_seconds=120.0,
    )
    with OrmSession(engine) as db:
        claimed = claim_next_job(db, worker_id=worker.worker_id)
        if claimed is not None:
            jid = claimed.id
            db.commit()
            worker._execute_job(engine, jid)

    assert called["n"] == 0

    # analyst can read summary
    r = client.get("/api/v1/system/update-check")
    assert r.status_code == 200
    assert r.json()["status"] == "disabled"

    # analyst cannot trigger
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    r = client.post("/api/v1/system/update-check", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 403

    # ESS cannot read/trigger
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    r = client.get("/api/v1/system/update-check")
    assert r.status_code == 403
    r = client.post("/api/v1/system/update-check", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 403

    get_settings.cache_clear()


@requires_live_db
def test_update_check_mocked_success(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _create_user("admin@example.com", "admin")
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "true")
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def read(self, _n: int = -1) -> bytes:
            return json.dumps(
                {
                    "tag_name": "v9.9.9",
                    "html_url": "https://github.com/example/repo/releases/tag/v9.9.9",
                }
            ).encode()

    def _fake_urlopen(*_a: object, **_k: object) -> _Resp:
        return _Resp()

    monkeypatch.setattr("libreschedule.services.system_ops.urlopen", _fake_urlopen)
    # enable setting
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    # turn setting on
    r = client.put(
        "/api/v1/settings/update_check",
        json={"value": {"enabled": True, "repo": "example/repo"}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    r = client.post("/api/v1/system/update-check", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["kind"] == "update_check"
    assert job["status"] == "queued"

    # Execute the queued job (mocked outbound).
    from libreschedule.core.jobs import claim_next_job, register_builtin_handlers
    from libreschedule.db import get_engine
    from libreschedule.worker.runner import Worker
    from sqlalchemy.orm import Session as OrmSession

    register_builtin_handlers()
    engine = get_engine()
    worker = Worker(
        worker_id="test-worker",
        poll_seconds=0.1,
        heartbeat_seconds=1.0,
        stale_seconds=120.0,
    )
    with OrmSession(engine) as db:
        claimed = claim_next_job(db, worker_id=worker.worker_id)
        if claimed is not None:
            jid = claimed.id
            db.commit()
            worker._execute_job(engine, jid)

    # cached GET
    r = client.get("/api/v1/system/update-check")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["latest"] == "v9.9.9"
    assert body["compare_url"].endswith("/v9.9.9")
    assert body["checked_at"]
    get_settings.cache_clear()


def _run_queued_update_check(client: TestClient) -> None:
    r = client.post("/api/v1/system/update-check", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 202, r.text

    from libreschedule.core.jobs import claim_next_job, register_builtin_handlers
    from libreschedule.db import get_engine
    from libreschedule.worker.runner import Worker
    from sqlalchemy.orm import Session as OrmSession

    register_builtin_handlers()
    engine = get_engine()
    worker = Worker(
        worker_id="test-worker",
        poll_seconds=0.1,
        heartbeat_seconds=1.0,
        stale_seconds=120.0,
    )
    with OrmSession(engine) as db:
        claimed = claim_next_job(db, worker_id=worker.worker_id)
        if claimed is not None:
            jid = claimed.id
            db.commit()
            worker._execute_job(engine, jid)


@requires_live_db
def test_update_check_no_releases_falls_back_to_latest_tag(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin@example.com", "admin")
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "true")
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    calls: list[str] = []

    class _Resp:
        def __init__(self, payload: object) -> None:
            self._payload = payload

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def read(self, _n: int = -1) -> bytes:
            return json.dumps(self._payload).encode()

    def _fake_urlopen(req: object, **_k: object) -> _Resp:
        url = getattr(req, "full_url", "")
        calls.append(str(url))
        if str(url).endswith("/releases/latest"):
            raise HTTPError(str(url), 404, "Not Found", {}, None)  # type: ignore[arg-type]
        if str(url).endswith("/tags?per_page=1"):
            return _Resp([{"name": "v0.2.0"}])
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr("libreschedule.services.system_ops.urlopen", _fake_urlopen)
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.put(
        "/api/v1/settings/update_check",
        json={"value": {"enabled": True, "repo": "example/repo"}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    _run_queued_update_check(client)

    r = client.get("/api/v1/system/update-check")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["latest"] == "v0.2.0"
    assert body["compare_url"] == "https://github.com/example/repo/tree/v0.2.0"
    assert body["last_error"] is None
    assert any(url.endswith("/releases/latest") for url in calls)
    assert any(url.endswith("/tags?per_page=1") for url in calls)
    get_settings.cache_clear()


@requires_live_db
def test_update_check_no_releases_or_tags_is_not_an_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin@example.com", "admin")
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "true")
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def read(self, _n: int = -1) -> bytes:
            return b"[]"

    def _fake_urlopen(req: object, **_k: object) -> _Resp:
        url = str(getattr(req, "full_url", ""))
        if url.endswith("/releases/latest"):
            raise HTTPError(url, 404, "Not Found", {}, None)  # type: ignore[arg-type]
        if url.endswith("/tags?per_page=1"):
            return _Resp()
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr("libreschedule.services.system_ops.urlopen", _fake_urlopen)
    _login(client, "admin@example.com")
    csrf = _csrf(client)
    r = client.put(
        "/api/v1/settings/update_check",
        json={"value": {"enabled": True, "repo": "example/repo"}},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200, r.text

    _run_queued_update_check(client)

    r = client.get("/api/v1/system/update-check")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["latest"] is None
    assert body["compare_url"] == "https://github.com/example/repo/releases"
    assert body["last_error"] is None
    get_settings.cache_clear()


@requires_live_db
def test_backup_endpoints_rbac_and_list(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    _create_user("ess@example.com", "ess")
    _make_backup_dir(tmp_path, "20261230T120000Z")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    _login(client, "admin@example.com")
    r = client.get("/api/v1/backups")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["checksum_status"] == "verified"

    # download
    r = client.get("/api/v1/backups/20261230T120000Z/download?file=manifest.json")
    assert r.status_code == 200
    assert "backup_id" in r.text

    # analyst forbidden
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    assert client.get("/api/v1/backups").status_code == 403
    r = client.post("/api/v1/backups", headers={"X-CSRF-Token": _csrf(client)})
    assert r.status_code == 403

    # ess forbidden
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "ess@example.com")
    assert client.get("/api/v1/backups").status_code == 403
    get_settings.cache_clear()


@requires_live_db
def test_audit_filters_and_analyst_scope(client: TestClient) -> None:
    admin_id = _create_user("admin@example.com", "admin")
    _create_user("analyst@example.com", "analyst")
    # seed audit rows directly
    with OrmSession(get_engine()) as db:
        from libreschedule.core.audit import write_audit

        write_audit(
            db,
            action="settings.update",
            resource_type="setting",
            actor_user_id=admin_id,
            actor_role="admin",
        )
        write_audit(
            db,
            action="schedule.publish",
            resource_type="schedule",
            actor_user_id=admin_id,
            actor_role="admin",
        )
        db.commit()

    _login(client, "admin@example.com")
    r = client.get("/api/v1/audit?action=schedule.publish")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["action"] == "schedule.publish"

    # analyst scoped: schedule audit is Admin-only now; settings stays hidden too
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)})
    _login(client, "analyst@example.com")
    r = client.get("/api/v1/audit")
    assert r.status_code == 200
    actions = [i["action"] for i in r.json()["items"]]
    assert "schedule.publish" not in actions
    assert "settings.update" not in actions

    # analyst cannot export
    r = client.get("/api/v1/audit/export")
    assert r.status_code == 403


@requires_live_db
def test_update_check_daily_schedule_idempotent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = client  # ensure DB/migrations are set up
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "false")
    from libreschedule.config import get_settings

    get_settings.cache_clear()

    from libreschedule.core.jobs import register_builtin_handlers
    from libreschedule.db import get_engine
    from libreschedule.services.system_ops import (
        daily_update_check_scope_key,
        enqueue_daily_update_check,
    )
    from sqlalchemy.orm import Session as OrmSession

    register_builtin_handlers()
    engine = get_engine()
    with OrmSession(engine) as db:
        j1 = enqueue_daily_update_check(db)
        db.commit()
        assert j1 is not None
        j1_id = j1.id
        assert j1.kind == "update_check"
        assert j1.scope_key == daily_update_check_scope_key()

    with OrmSession(engine) as db:
        j2 = enqueue_daily_update_check(db)
        db.commit()
        assert j2 is not None
        assert j2.id == j1_id  # same day => idempotent

    get_settings.cache_clear()
