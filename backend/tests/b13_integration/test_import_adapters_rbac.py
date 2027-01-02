# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import User
from sqlalchemy.orm import Session as OrmSession

from .helpers import PASSWORD, csrf_headers, login, login_admin, upload_csv

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def _make_user(email: str, role: str) -> None:
    with OrmSession(get_engine()) as db:
        db.add(
            User(email=email, password_hash=hash_password(PASSWORD), role_code=role, active=True)
        )
        db.commit()


def test_analyst_cannot_import_users_type(client: TestClient) -> None:
    headers = login_admin(client)
    batch = upload_csv(
        client,
        headers,
        "users.csv",
        "email,role_code,employee_number,display_name\nx@example.com,ess,,X\n",
    )
    bid = batch["id"]
    # create analyst and login as analyst
    _make_user("analyst@example.com", "analyst")
    login(client, "analyst@example.com")
    a_headers = csrf_headers(client)
    r = client.post(f"/api/v1/imports/{bid}/type", json={"type": "users"}, headers=a_headers)
    assert r.status_code == 403
    assert client.get("/api/v1/imports").status_code == 403
    assert client.get("/api/v1/imports/templates/sites?format=csv").status_code == 403
    r = client.post(
        "/api/v1/imports/uploads",
        files={"file": ("sites.csv", b"site_code,name,timezone\nS1,Site,UTC\n", "text/csv")},
        headers=a_headers,
    )
    assert r.status_code == 403
