# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.db import get_engine
from libreschedule.models import Employee, EmploymentStatus

from .helpers import login_admin, run_import

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def test_deactivate_missing_employees(client: TestClient) -> None:
    headers = login_admin(client)
    # seed prerequisites
    run_import(
        client,
        headers,
        import_type="sites",
        csv_text="site_code,name,timezone,address\nS1,Site 1,UTC,\n",
    )
    run_import(
        client,
        headers,
        import_type="teams",
        csv_text="team_code,name,site_code\nT1,Team 1,S1\n",
        confirm_duplicate=False,
    )
    run_import(client, headers, import_type="job_roles", csv_text="role_code,name\nR1,Role 1\n")
    # two employees
    csv2 = (
        "employee_number,first_name,last_name,email,site_code,team_code,role_code,employment_status,contracted_hours_per_week,max_hours_per_week,seniority_date,create_ess_account\n"
        "E1,A,One,,S1,T1,R1,active,40,40,,false\n"
        "E2,B,Two,,S1,T1,R1,active,40,40,,false\n"
    )
    run_import(client, headers, import_type="employees", csv_text=csv2)
    # re-import only E1 with deactivate_missing
    csv1 = (
        "employee_number,first_name,last_name,email,site_code,team_code,role_code,employment_status,contracted_hours_per_week,max_hours_per_week,seniority_date,create_ess_account\n"
        "E1,A,One,,S1,T1,R1,active,40,40,,false\n"
    )
    b = run_import(
        client,
        headers,
        import_type="employees",
        csv_text=csv1,
        confirm_duplicate=True,
        deactivate_missing=True,
    )
    assert b["status"] == "committed"
    with OrmSession(get_engine()) as db:
        e2 = db.scalar(select(Employee).where(Employee.employee_number == "E2"))
        assert e2 is not None
        assert e2.employment_status == EmploymentStatus.INACTIVE
        assert e2.archived_at is not None
        e1 = db.scalar(select(Employee).where(Employee.employee_number == "E1"))
        assert e1 is not None
        assert e1.archived_at is None


def test_deactivate_missing_rejected_for_sites(client: TestClient) -> None:
    headers = login_admin(client)
    from .helpers import poll_job, upload_csv

    batch = upload_csv(
        client, headers, "sites.csv", "site_code,name,timezone,address\nS1,Site 1,UTC,\n"
    )
    bid = batch["id"]
    r = client.post(f"/api/v1/imports/{bid}/type", json={"type": "sites"}, headers=headers)
    assert r.status_code == 200
    r = client.post(f"/api/v1/imports/{bid}/validate", headers=headers)
    poll_job(client, r.json()["validate_job_id"])
    r = client.post(f"/api/v1/imports/{bid}/dry-run", headers=headers)
    poll_job(client, r.json()["dry_run_job_id"])
    r = client.post(
        f"/api/v1/imports/{bid}/commit",
        json={"confirm": True, "allow_partial": False, "deactivate_missing": True},
        headers={**headers, "Idempotency-Key": "dm-sites"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == "deactivate_missing_unsupported"
