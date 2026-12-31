# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.db import get_engine
from libreschedule.models import TokenKind, User, UserToken

from .helpers import login_admin, run_import

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def _seed_prereqs(client: TestClient, headers: dict[str, str]) -> None:
    run_import(
        client,
        headers,
        import_type="sites",
        csv_text="site_code,name,timezone,address\nS1,Site 1,UTC,\n",
    )
    run_import(
        client, headers, import_type="teams", csv_text="team_code,name,site_code\nT1,Team 1,S1\n"
    )
    run_import(client, headers, import_type="job_roles", csv_text="role_code,name\nR1,Role 1\n")


def test_employee_import_creates_ess_invite(client: TestClient) -> None:
    headers = login_admin(client)
    _seed_prereqs(client, headers)
    csv1 = (
        "employee_number,first_name,last_name,email,site_code,team_code,role_code,employment_status,contracted_hours_per_week,max_hours_per_week,seniority_date,create_ess_account\n"
        "E1,A,One,a.one@example.com,S1,T1,R1,active,40,40,,true\n"
    )
    b = run_import(client, headers, import_type="employees", csv_text=csv1)
    assert b["status"] == "committed"
    with OrmSession(get_engine()) as db:
        user = db.scalar(select(User).where(User.email == "a.one@example.com"))
        assert user is not None
        assert user.role_code == "ess"
        assert user.employee_id is not None
        assert user.must_change_password is True
        tokens = list(
            db.scalars(
                select(UserToken).where(
                    UserToken.user_id == user.id, UserToken.kind == TokenKind.INVITE
                )
            )
        )
        assert len(tokens) == 1
        assert tokens[0].expires_at > datetime.now(UTC) + timedelta(days=6)
        assert tokens[0].expires_at < datetime.now(UTC) + timedelta(days=8)
        assert tokens[0].used_at is None

    # re-import same row does not duplicate user/token
    b2 = run_import(client, headers, import_type="employees", csv_text=csv1, confirm_duplicate=True)
    assert b2["status"] == "committed"
    with OrmSession(get_engine()) as db:
        users = list(db.scalars(select(User).where(User.email == "a.one@example.com")))
        assert len(users) == 1
        tokens = list(
            db.scalars(
                select(UserToken).where(
                    UserToken.user_id == users[0].id, UserToken.kind == TokenKind.INVITE
                )
            )
        )
        assert len(tokens) == 1
