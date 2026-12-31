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


def test_missing_site_reference_reports_unknown_site(client: TestClient) -> None:
    headers = login_admin(client)
    csv1 = "team_code,name,site_code\nT1,Team 1,NOPE\n"
    b = run_import(client, headers, import_type="teams", csv_text=csv1, allow_partial=True)
    # dry-run/commit should have produced row error
    r = client.get(f"/api/v1/imports/{b['id']}/rows")
    assert r.status_code == 200
    rows = r.json()["items"]
    assert len(rows) == 1
    codes = [e.get("code") for e in (rows[0].get("errors") or [])]
    assert "unknown_site" in codes
