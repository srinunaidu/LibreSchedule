# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from .helpers import login_admin, run_import

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def test_invite_csv_one_time_admin_download(client: TestClient) -> None:
    headers = login_admin(client)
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
    csv1 = (
        "employee_number,first_name,last_name,email,site_code,team_code,role_code,employment_status,contracted_hours_per_week,max_hours_per_week,seniority_date,create_ess_account\n"
        "E1,A,One,a.one@example.com,S1,T1,R1,active,40,40,,true\n"
    )
    b = run_import(client, headers, import_type="employees", csv_text=csv1)
    invites = (b.get("result") or {}).get("invites") or {}
    assert invites.get("count") == 1
    # no plaintext token in batch result
    assert "token" not in str(b.get("result") or {}).lower()

    r = client.get(f"/api/v1/imports/{b['id']}/invites.csv")
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    body = r.text
    assert "a.one@example.com" in body
    assert "invite_token" in body.splitlines()[0]

    # one-time: second download blocked
    r2 = client.get(f"/api/v1/imports/{b['id']}/invites.csv")
    assert r2.status_code in (404, 410)
