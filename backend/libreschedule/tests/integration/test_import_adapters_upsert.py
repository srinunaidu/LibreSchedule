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


def test_sites_upsert_and_reimport_noop(client: TestClient) -> None:
    headers = login_admin(client)
    csv1 = "site_code,name,timezone,address\nS1,Site 1,UTC,\n"
    b1 = run_import(client, headers, import_type="sites", csv_text=csv1)
    assert b1["status"] == "committed"
    # re-commit same batch is no-op
    r = client.post(
        f"/api/v1/imports/{b1['id']}/commit",
        json={"confirm": True, "allow_partial": False},
        headers={**headers, "Idempotency-Key": "noop-1"},
    )
    assert r.status_code == 200
    # re-import same logical rows -> skip/no duplicates
    b2 = run_import(client, headers, import_type="sites", csv_text=csv1, confirm_duplicate=True)
    assert b2["status"] == "committed"
    counts = (b2.get("result") or {}).get("commit", {}).get("counts", {})
    assert counts.get("create", 0) == 0
    assert counts.get("error", 0) == 0
