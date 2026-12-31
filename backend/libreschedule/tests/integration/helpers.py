# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import User

PASSWORD = "CorrectHorseBatteryStaple"


def bootstrap_admin(email: str = "admin@example.com") -> User:
    with OrmSession(get_engine()) as db:
        u = User(email=email, password_hash=hash_password(PASSWORD), role_code="admin", active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def login_admin(client: TestClient, email: str = "admin@example.com") -> dict[str, str]:
    bootstrap_admin(email)
    login(client, email)
    token = client.cookies.get("ls_csrf") or ""
    return {"X-CSRF-Token": token}


def poll_job(client: TestClient, job_id: int, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/v1/jobs/{job_id}")
        if r.status_code == 200:
            data = r.json()
            if data["status"] in {"succeeded", "failed", "cancelled"}:
                return data
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


def upload_csv(
    client: TestClient, headers: dict[str, str], filename: str, content: str
) -> dict[str, Any]:
    r = client.post(
        "/api/v1/imports/uploads",
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["batch"]


def run_import(
    client: TestClient,
    headers: dict[str, str],
    *,
    import_type: str,
    csv_text: str,
    allow_partial: bool = False,
    deactivate_missing: bool = False,
    confirm_duplicate: bool = False,
    expect_commit: int = 200,
) -> dict[str, Any]:
    batch = upload_csv(client, headers, f"{import_type}.csv", csv_text)
    bid = batch["id"]
    r = client.post(
        f"/api/v1/imports/{bid}/type",
        json={"type": import_type, "confirm_duplicate": confirm_duplicate},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    r = client.post(f"/api/v1/imports/{bid}/validate", headers=headers)
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("validate_job_id"):
        poll_job(client, batch["validate_job_id"])
    r = client.post(f"/api/v1/imports/{bid}/dry-run", headers=headers)
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("dry_run_job_id"):
        poll_job(client, batch["dry_run_job_id"])
    r = client.post(
        f"/api/v1/imports/{bid}/commit",
        json={
            "confirm": True,
            "allow_partial": allow_partial,
            "deactivate_missing": deactivate_missing,
        },
        headers={**headers, "Idempotency-Key": f"test-{bid}-{import_type}-{time.time()}"},
    )
    if expect_commit != 200:
        return {
            "status_code": r.status_code,
            "body": r.json()
            if r.headers.get("content-type", "").startswith("application/json")
            else r.text,
            "batch_id": bid,
        }
    assert r.status_code == 200, r.text
    batch = r.json()
    if batch.get("commit_job_id"):
        poll_job(client, batch["commit_job_id"])
    r = client.get(f"/api/v1/imports/{bid}")
    assert r.status_code == 200, r.text
    return r.json()
