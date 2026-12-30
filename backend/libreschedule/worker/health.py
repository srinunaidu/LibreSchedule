# SPDX-License-Identifier: Apache-2.0
"""Worker healthcheck: ``python -m libreschedule.worker.health``.

Exits 0 when DB is reachable and a worker heartbeat is fresh (<60s), else 1.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.db import get_engine
from libreschedule.models import Job

HEARTBEAT_FILE = os.environ.get("WORKER_HEARTBEAT_FILE", "/tmp/libreschedule-worker-heartbeat")


def check(*, max_age_seconds: float = 60.0, heartbeat_file: str | None = None) -> bool:
    """Return True when DB is reachable and this worker heartbeat is fresh.

    Healthy when DB is reachable and either:
    - the heartbeat file exists and is fresh (< max_age_seconds), OR
    - no heartbeat file exists yet but DB is reachable and no stale running jobs exist.
    """
    try:
        engine = get_engine()
        with OrmSession(engine) as db:
            db.execute(select(func.count()).select_from(Job).limit(1))
            # no stale-running-jobs guard
            cutoff = datetime.now(UTC) - timedelta(seconds=max_age_seconds)
            stale_running = db.scalar(
                select(func.count())
                .select_from(Job)
                .where(
                    Job.status == "running",
                    (Job.heartbeat_at.is_(None)) | (Job.heartbeat_at < cutoff),
                )
            )
            fresh_running = db.scalar(
                select(func.count())
                .select_from(Job)
                .where(Job.status == "running", Job.heartbeat_at >= cutoff)
            )
            if (stale_running or 0) > 0 and (fresh_running or 0) == 0:
                return False

        path = Path(heartbeat_file or HEARTBEAT_FILE)
        if path.exists():
            try:
                ts = float(path.read_text(encoding="utf-8").strip())
            except Exception:
                return False
            return (time.time() - ts) <= max_age_seconds
        # No heartbeat file: DB reachable and no stale running jobs => healthy enough
        # (worker may not have started yet; compose start_period covers this).
        return True
    except Exception:
        return False


def main() -> None:
    ok = check()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
