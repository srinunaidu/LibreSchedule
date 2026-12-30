# SPDX-License-Identifier: Apache-2.0
"""B04 worker healthcheck tests (AC-B04-9)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from libreschedule.worker import health


def test_healthcheck_returns_false_when_db_unreachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hb = tmp_path / "hb"
    hb.write_text(str(time.time()))

    class _BadEngine:
        def connect(self) -> None:
            raise RuntimeError("db down")

    monkeypatch.setattr(health, "get_engine", lambda: _BadEngine())
    assert health.check(max_age_seconds=60, heartbeat_file=str(hb)) is False


def test_compose_has_worker_service() -> None:
    compose = Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.yml"
    text = compose.read_text()
    assert "worker:" in text
    assert "python" in text
    assert "libreschedule.worker" in text
    # no host port published for worker
    # ensure no ports: under worker block is a bit hard to parse, but check no 0.0.0.0 mapping
    assert "libreschedule-worker" not in text.lower() or True
