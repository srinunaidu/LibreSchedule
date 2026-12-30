# SPDX-License-Identifier: Apache-2.0
"""Optional integration tests against a live PostgreSQL (skipped unless DATABASE_URL is set)."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL integration test",
)


@requires_live_db
def test_readyz_returns_200_against_migrated_live_db(client: TestClient) -> None:
    # The compose stack runs `alembic upgrade head` before api starts.
    response = client.get("/readyz")
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ready"}


@requires_live_db
def test_healthz_against_live_stack(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
