# SPDX-License-Identifier: Apache-2.0
"""Worker runner loop (B04)."""

from __future__ import annotations

import logging
import os
import select
import signal
import socket
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.jobs import (
    JobCancelled,
    JobContext,
    claim_next_job,
    get_handler,
    mark_cancelled,
    mark_failed_or_requeue,
    mark_succeeded,
    reclaim_stale_jobs,
    register_builtin_handlers,
    sanitize_error,
)
from libreschedule.db import get_engine
from libreschedule.logging import configure_logging
from libreschedule.models import Job

logger = logging.getLogger("libreschedule.worker")


def _default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Worker:
    worker_id: str
    poll_seconds: float = 2.0
    heartbeat_seconds: float = 15.0
    stale_seconds: float = 120.0
    cancel_grace_seconds: float = 15.0
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _current_job_id: int | None = field(default=None, repr=False)
    _last_heartbeat_monotonic: float = field(default_factory=time.monotonic, repr=False)

    def stop(self) -> None:
        self._stop.set()

    @property
    def stop_requested(self) -> bool:
        return self._stop.is_set()

    heartbeat_file: str = field(
        default_factory=lambda: os.environ.get(
            "WORKER_HEARTBEAT_FILE", "/tmp/libreschedule-worker-heartbeat"
        )
    )

    def note_heartbeat(self) -> None:
        self._last_heartbeat_monotonic = time.monotonic()
        try:
            p = Path(self.heartbeat_file)
            p.write_text(str(time.time()), encoding="utf-8")
        except Exception:
            pass

    def is_healthy(self, *, now_monotonic: float | None = None) -> bool:
        now_m = time.monotonic() if now_monotonic is None else now_monotonic
        # Healthy if we've heartbeated recently (worker loop alive).
        return (now_m - self._last_heartbeat_monotonic) <= max(60.0, self.heartbeat_seconds * 4)

    def serve_forever(self) -> None:
        engine = get_engine()
        register_builtin_handlers()
        self.note_heartbeat()
        logger.info("worker_start", extra={"worker_id": self.worker_id})
        # Reclaim stale jobs on startup.
        with OrmSession(engine) as db:
            reclaimed = reclaim_stale_jobs(db, stale_seconds=self.stale_seconds)
            db.commit()
        if reclaimed:
            logger.info("worker_reclaimed_stale", extra={"count": reclaimed})

        listen_conn = None
        listen_raw = None
        try:
            listen_conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            listen_conn.execute(text("LISTEN jobs_ready"))
            # obtain raw DBAPI connection for select()
            listen_raw = listen_conn.connection.dbapi_connection
        except Exception:
            logger.warning("worker_listen_unavailable", exc_info=True)
            listen_conn = None
            listen_raw = None

        last_daily_update_check_day: str | None = None
        last_daily_import_purge_day: str | None = None
        last_daily_demand_purge_day: str | None = None
        last_scheduler_tick_at: float = 0.0

        def _maybe_schedule_daily_update_check() -> None:
            nonlocal last_daily_update_check_day
            day = datetime.now(UTC).strftime("%Y-%m-%d")
            if last_daily_update_check_day == day:
                return
            try:
                from libreschedule.services.system_ops import enqueue_daily_update_check

                with OrmSession(engine) as db:
                    enqueue_daily_update_check(db)
                    db.commit()
                last_daily_update_check_day = day
            except Exception:
                logger.warning("worker_daily_update_check_schedule_failed", exc_info=True)

        def _maybe_schedule_daily_import_purge() -> None:
            nonlocal last_daily_import_purge_day
            day = datetime.now(UTC).strftime("%Y-%m-%d")
            if last_daily_import_purge_day == day:
                return
            try:
                from libreschedule.services.imports import enqueue_daily_import_purge

                with OrmSession(engine) as db:
                    enqueue_daily_import_purge(db)
                    db.commit()
                last_daily_import_purge_day = day
            except Exception:
                logger.warning("worker_daily_import_purge_schedule_failed", exc_info=True)

        def _maybe_schedule_daily_demand_purge() -> None:
            nonlocal last_daily_demand_purge_day
            day = datetime.now(UTC).strftime("%Y-%m-%d")
            if last_daily_demand_purge_day == day:
                return
            try:
                from libreschedule.services.demand import enqueue_daily_demand_purge

                with OrmSession(engine) as db:
                    enqueue_daily_demand_purge(db)
                    db.commit()
                last_daily_demand_purge_day = day
            except Exception:
                logger.warning("worker_daily_demand_purge_schedule_failed", exc_info=True)

        def _maybe_dispatch_due_job_schedules() -> None:
            nonlocal last_scheduler_tick_at
            now_m = time.monotonic()
            if (now_m - last_scheduler_tick_at) < 15.0:
                return
            try:
                from libreschedule.services.job_schedules import dispatch_due_schedules

                with OrmSession(engine) as db:
                    dispatched = dispatch_due_schedules(db, worker_id=self.worker_id)
                    db.commit()
                last_scheduler_tick_at = now_m
                if dispatched:
                    logger.info("worker_dispatched_job_schedules", extra={"count": dispatched})
            except Exception:
                logger.warning("worker_job_schedule_dispatch_failed", exc_info=True)

        _maybe_schedule_daily_update_check()
        _maybe_schedule_daily_import_purge()
        _maybe_schedule_daily_demand_purge()
        _maybe_dispatch_due_job_schedules()

        try:
            while not self.stop_requested:
                self.note_heartbeat()
                _maybe_schedule_daily_update_check()
                _maybe_schedule_daily_import_purge()
                _maybe_schedule_daily_demand_purge()
                _maybe_dispatch_due_job_schedules()
                # Reclaim stale on each cycle.
                try:
                    with OrmSession(engine) as db:
                        reclaimed = reclaim_stale_jobs(db, stale_seconds=self.stale_seconds)
                        db.commit()
                        if reclaimed:
                            logger.info("worker_reclaimed_stale", extra={"count": reclaimed})
                except Exception:
                    logger.error("worker_reclaim_error", exc_info=True)

                job_id: int | None = None
                try:
                    with OrmSession(engine) as db:
                        job = claim_next_job(db, worker_id=self.worker_id)
                        job_id = job.id if job is not None else None
                        db.commit()
                except Exception:
                    logger.error("worker_claim_error", exc_info=True)

                if job_id is None:
                    self._wait_for_notify(listen_raw)
                    continue

                self._execute_job(engine, job_id)
        finally:
            if listen_conn is not None:
                import contextlib

                with contextlib.suppress(Exception):
                    listen_conn.close()
            logger.info("worker_stop", extra={"worker_id": self.worker_id})

    def _wait_for_notify(self, raw_conn: Any) -> None:
        timeout = max(0.2, float(self.poll_seconds))
        if raw_conn is None:
            self._stop.wait(timeout)
            return
        try:
            # psycopg3 connection
            if hasattr(raw_conn, "poll"):
                # drain any pending notifications
                while True:
                    ready, _, _ = select.select([raw_conn], [], [], timeout)
                    if not ready:
                        return
                    raw_conn.poll()
                    # consume notifies if present
                    notifies = getattr(raw_conn, "notifies", None)
                    if notifies is not None:
                        # psycopg3: notifies is a generator/queue; drain
                        if hasattr(notifies, "clear"):
                            notifies.clear()
                        else:
                            try:
                                while True:
                                    n = notifies.pop(0)
                                    _ = n
                            except Exception:
                                pass
                    # after draining, return to claim immediately
                    return
            else:
                self._stop.wait(timeout)
        except Exception:
            # fall back to sleep
            self._stop.wait(timeout)

    def _execute_job(self, engine: Any, job_id: int) -> None:
        self._current_job_id = job_id
        logger.info("job_start", extra={"job_id": job_id, "worker_id": self.worker_id})
        stop_hb = threading.Event()
        cancel_event = threading.Event()

        def _hb_loop() -> None:
            while not stop_hb.wait(max(1.0, float(self.heartbeat_seconds))):
                try:
                    with engine.begin() as conn:
                        conn.execute(
                            text(
                                """
                                UPDATE jobs
                                SET heartbeat_at = now(), updated_at = now()
                                WHERE id = :id AND status = 'running'
                                """
                            ),
                            {"id": job_id},
                        )
                        # Contract: worker checks cancel_requested at least every heartbeat tick.
                        row = conn.execute(
                            text("SELECT cancel_requested FROM jobs WHERE id = :id"),
                            {"id": job_id},
                        ).first()
                        if row is not None and bool(row[0]):
                            cancel_event.set()
                    self.note_heartbeat()
                except Exception:
                    logger.warning("job_heartbeat_error", exc_info=True, extra={"job_id": job_id})

        hb_thread = threading.Thread(target=_hb_loop, name=f"job-hb-{job_id}", daemon=True)
        hb_thread.start()
        try:
            with OrmSession(engine) as db:
                job = db.get(Job, job_id)
                if job is None:
                    return
                # If cancel was requested before start
                if job.cancel_requested:
                    mark_cancelled(db, job)
                    db.commit()
                    return
                handler = get_handler(job.kind)
                if handler is None:
                    mark_failed_or_requeue(
                        db, job, error=f"no handler registered for kind {job.kind}"
                    )
                    db.commit()
                    return
                ctx = JobContext(
                    db=db, job=job, worker_id=self.worker_id, cancel_event=cancel_event
                )
                try:
                    result = handler(ctx, job)
                except JobCancelled:
                    # ensure session is usable
                    db.rollback()
                    job2 = db.get(Job, job_id)
                    if job2 is not None:
                        mark_cancelled(db, job2)
                        db.commit()
                    return
                except Exception as exc:
                    db.rollback()
                    job2 = db.get(Job, job_id)
                    if job2 is not None:
                        if job2.cancel_requested:
                            mark_cancelled(db, job2)
                        else:
                            mark_failed_or_requeue(db, job2, error=sanitize_error(exc))
                        db.commit()
                    logger.info(
                        "job_failed",
                        extra={"job_id": job_id, "error": sanitize_error(exc)},
                    )
                    return
                # success path - but check cancel requested (race)
                db.refresh(job)
                if job.cancel_requested:
                    mark_cancelled(db, job)
                    db.commit()
                    return
                mark_succeeded(db, job, result=result)
                db.commit()
                logger.info("job_succeeded", extra={"job_id": job_id})
        finally:
            stop_hb.set()
            hb_thread.join(timeout=2)
            self._current_job_id = None
            self.note_heartbeat()


def run_worker(*, once: bool = False) -> Worker:
    """Run the worker loop. ``once`` is for tests (process one cycle)."""
    settings = get_settings()
    configure_logging(settings.log_level)
    worker_id = settings.worker_id or _default_worker_id()
    worker = Worker(
        worker_id=worker_id,
        poll_seconds=settings.worker_poll_seconds,
        heartbeat_seconds=settings.job_heartbeat_seconds,
        stale_seconds=settings.job_stale_seconds,
        cancel_grace_seconds=settings.job_cancel_grace_seconds,
    )

    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("worker_signal", extra={"signal": signum})
        worker.stop()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    if once:
        # run a single iteration: reclaim + claim/execute once then stop
        worker._stop.set()  # prevent loop
        # but we want one pass; call internals directly
        engine = get_engine()
        register_builtin_handlers()
        worker.note_heartbeat()
        with OrmSession(engine) as db:
            reclaim_stale_jobs(db, stale_seconds=worker.stale_seconds)
            db.commit()
        job_id: int | None = None
        with OrmSession(engine) as db:
            job = claim_next_job(db, worker_id=worker.worker_id)
            job_id = job.id if job is not None else None
            db.commit()
        if job_id is not None:
            worker._stop.clear()
            worker._execute_job(engine, job_id)
            worker._stop.set()
        return worker

    worker.serve_forever()
    return worker
