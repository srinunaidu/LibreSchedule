# SPDX-License-Identifier: Apache-2.0
"""B06 perf evidence (live PostgreSQL, DB-gated)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models.org import JobRole, Site
from libreschedule.models.workforce import Employee, EmploymentStatus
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
                    "TRUNCATE pattern_assignments, employee_skills, employees, "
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


def _create_admin(email: str = "admin@example.com") -> None:
    with OrmSession(get_engine()) as db:
        from libreschedule.models import User

        db.add(
            User(
                email=email,
                display_name=email,
                password_hash=hash_password(PASSWORD),
                role_code="admin",
                active=True,
                must_change_password=False,
            )
        )
        db.commit()


def _seed_10k() -> None:
    with OrmSession(get_engine()) as db:
        site = Site(code="S1", name="Site 1", timezone="UTC")
        role = JobRole(code="R1", name="Role 1")
        db.add_all([site, role])
        db.flush()
        db.bulk_save_objects(
            [
                Employee(
                    employee_number=f"E{i:05d}",
                    first_name="First",
                    last_name=f"Last{i:05d}",
                    email=f"e{i:05d}@example.com",
                    site_id=site.id,
                    team_id=None,
                    job_role_id=role.id,
                    employment_status=EmploymentStatus.ACTIVE,
                    contracted_hours_per_week=Decimal("40.00"),
                    max_hours_per_week=Decimal("48.00"),
                )
                for i in range(10000)
            ]
        )
        db.commit()


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    idx = max(0, int(0.95 * len(ordered)) - 1)
    return ordered[idx]


@requires_live_db
def test_employees_list_p95_under_300ms_10k(client: TestClient) -> None:
    _seed_10k()
    _create_admin()
    r = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": PASSWORD})
    assert r.status_code == 200, r.text

    # warmup
    for _ in range(5):
        rr = client.get("/api/v1/employees", params={"limit": 50, "offset": 0})
        assert rr.status_code == 200

    samples: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        rr = client.get("/api/v1/employees", params={"limit": 50, "offset": 0})
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert rr.status_code == 200
        assert rr.json()["total"] == 10000
        samples.append(elapsed_ms)

    p95 = _p95(samples)
    assert p95 < 300, f"p95={p95:.2f}ms samples={sorted(samples)[:3]}...{sorted(samples)[-3:]}"
