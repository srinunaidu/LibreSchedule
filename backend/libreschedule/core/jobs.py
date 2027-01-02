# SPDX-License-Identifier: Apache-2.0
"""Job queue core: enqueue, claim, transitions, registry (B04, AD-4).

No Redis. Postgres ``jobs`` table is the queue; workers claim with
``FOR UPDATE SKIP LOCKED`` and wake via ``NOTIFY jobs_ready`` + poll fallback.
"""

from __future__ import annotations

import logging
import random
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.permissions import ADMIN, ANALYST_AUDIT_ACTION_PREFIXES
from libreschedule.errors import CODE_INVALID_TRANSITION, ProblemError
from libreschedule.models import Job, JobStatus

logger = logging.getLogger("libreschedule.jobs")

NOTIFY_CHANNEL = "jobs_ready"

# Analyst-visible job kind prefixes (owner decision 2026-12-30). Includes the
# audit-action prefix family plus explicit solver/forecast/import/schedule job
# families. Admin-only kinds (backup.*, system.*, ...) are not listed.
ANALYST_JOB_KIND_PREFIXES: frozenset[str] = frozenset(
    set(ANALYST_AUDIT_ACTION_PREFIXES) | {"solver.", "forecast.", "import.", "schedule."}
)

# Job kinds registered in code. Handlers are attached at worker startup (or in tests).
Handler = Callable[["JobContext", Job], dict[str, Any] | None]
_REGISTRY: dict[str, Handler] = {}


class JobCancelled(Exception):
    """Raised by handlers / context when cooperative cancel is observed."""


@dataclass
class JobContext:
    """Handler-facing context passed by the worker."""

    db: OrmSession
    job: Job
    worker_id: str
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def set_progress(self, pct: int, message: str | None = None) -> None:
        pct = max(0, min(100, int(pct)))
        msg = message[:500] if message is not None else None
        bind = self.db.get_bind()
        engine = bind if isinstance(bind, Engine) else (bind.engine if bind is not None else None)
        if engine is None:
            self.job.progress_pct = pct
            if msg is not None:
                self.job.progress_message = msg
            self.job.heartbeat_at = utcnow()
            self.job.updated_at = utcnow()
            self.db.flush()
            return
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE jobs
                    SET progress_pct = :pct,
                        progress_message = CASE
                            WHEN :has_msg THEN :msg
                            ELSE progress_message
                        END,
                        heartbeat_at = now(),
                        updated_at = now()
                    WHERE id = :id AND status = 'running'
                    """
                ),
                {"pct": pct, "has_msg": msg is not None, "msg": msg, "id": self.job.id},
            )
        # Avoid holding a row lock in the handler's long-lived transaction.
        self.db.expire(self.job, ["progress_pct", "progress_message", "heartbeat_at", "updated_at"])

    def cancel_requested(self) -> bool:
        if self.cancel_event.is_set():
            return True
        self.db.refresh(self.job, attribute_names=["cancel_requested"])
        if bool(self.job.cancel_requested):
            self.cancel_event.set()
            return True
        return False

    def check_cancel(self) -> None:
        if self.cancel_requested():
            raise JobCancelled("cancelled")


def utcnow() -> datetime:
    return datetime.now(UTC)


def register_handler(kind: str, handler: Handler) -> None:
    _REGISTRY[kind] = handler


def get_handler(kind: str) -> Handler | None:
    return _REGISTRY.get(kind)


def is_registered_kind(kind: str) -> bool:
    return kind in _REGISTRY


def registered_kinds() -> set[str]:
    return set(_REGISTRY)


def clear_registry() -> None:
    _REGISTRY.clear()


def register_builtin_handlers() -> None:
    """Register built-in handlers (safe/demo). Idempotent."""
    if "test.sleep" not in _REGISTRY:
        register_handler("test.sleep", _handle_test_sleep)
    # B11 handlers (backup/update_check). Local import avoids cycles.
    try:
        from libreschedule.services.system_ops import register_b11_handlers

        register_b11_handlers()
    except Exception:
        # Keep core registry usable even if optional deps are missing.
        logger.debug("b11_handlers_not_registered", exc_info=True)
    # B12 import handlers.
    try:
        from libreschedule.services.imports import register_import_handlers

        register_import_handlers()
    except Exception:
        logger.debug("b12_import_handlers_not_registered", exc_info=True)
    # B14 demand handlers.
    try:
        from libreschedule.services.demand import register_demand_handlers

        register_demand_handlers()
    except Exception:
        logger.debug("b14_demand_handlers_not_registered", exc_info=True)

    # B15 forecast handlers.
    try:
        from libreschedule.services.forecasting import register_forecast_handlers

        register_forecast_handlers()
    except Exception:
        logger.debug("b15_forecast_handlers_not_registered", exc_info=True)

    # B22 swap expiry handler.
    try:
        from libreschedule.services.swaps import register_swap_handlers

        register_swap_handlers()
    except Exception:
        logger.debug("b22_swap_handlers_not_registered", exc_info=True)

    # B17 solver handlers.
    try:
        from libreschedule.services.solver import register_solver_handlers

        register_solver_handlers()
    except Exception:
        logger.debug("b17_solver_handlers_not_registered", exc_info=True)

    # V06-S5 scheduleable job handlers.
    try:
        from libreschedule.services.job_schedules import register_job_schedule_handlers

        register_job_schedule_handlers()
    except Exception:
        logger.debug("v06_schedule_handlers_not_registered", exc_info=True)

    # B24 alerts evaluation handler.
    try:
        from libreschedule.services.insights import register_insight_handlers

        register_insight_handlers()
    except Exception:
        logger.debug("b24_insight_handlers_not_registered", exc_info=True)


def _handle_test_sleep(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Test/demo handler: sleeps in short steps, supports cancel/progress.

    Payload: {"steps": int=1, "seconds": float=0.05, "fail_times": int=0}
    ``fail_times`` fails the first N attempts (for retry tests) by raising.
    """
    import time

    payload = job.payload or {}
    steps = max(1, int(payload.get("steps", 1)))
    seconds = float(payload.get("seconds", 0.05))
    fail_times = int(payload.get("fail_times", 0))
    if job.attempts <= fail_times:
        raise RuntimeError(f"intentional failure (attempt {job.attempts}/{fail_times})")
    for i in range(steps):
        ctx.check_cancel()
        ctx.set_progress(int(((i + 1) / steps) * 100), f"step {i + 1}/{steps}")
        time.sleep(seconds)
    return {"ok": True, "steps": steps, "attempts": job.attempts}


def sanitize_error(exc: BaseException | str) -> str:
    """Return a safe, non-secret, non-stack error string."""
    msg = str(exc) if not isinstance(exc, str) else exc
    msg = " ".join(msg.split())
    if not msg:
        msg = "error"
    # Cap length; never include stack/SQL.
    return msg[:500]


def backoff_seconds(attempts: int, *, max_delay: float = 300.0, base: float = 5.0) -> float:
    """Exponential backoff with +-20% jitter (contract §3)."""
    # attempts is the number of attempts already made (>=1 after a failure).
    raw = min(max_delay, base * (2 ** max(0, attempts)))
    jitter: float = random.uniform(0.8, 1.2)  # noqa: S311 - non-crypto jitter
    return float(raw * jitter)


def analyst_can_access_kind(kind: str) -> bool:
    return any(kind.startswith(prefix) for prefix in ANALYST_JOB_KIND_PREFIXES)


def can_read_job(*, role_code: str, user_id: int, job: Job) -> bool:
    if role_code == ADMIN:
        return True
    if role_code != "analyst":
        return False
    if job.created_by == user_id:
        return True
    return analyst_can_access_kind(job.kind)


def visible_jobs_filter(*, role_code: str, user_id: int) -> Any:
    """SQLAlchemy filter for jobs visible to the actor (for list endpoints later)."""
    if role_code == ADMIN:
        return True
    # Analyst: own jobs OR allowed kind prefixes.
    kind_filters = [Job.kind.like(f"{prefix}%") for prefix in ANALYST_JOB_KIND_PREFIXES]
    return or_(Job.created_by == user_id, *kind_filters)


def assert_can_access_job(*, role_code: str, user_id: int, job: Job) -> None:
    """Raise 404 for hidden Analyst/admin-only jobs, 403 for ESS/denied."""
    if role_code == ADMIN:
        return
    if role_code != "analyst":
        raise ProblemError(status=403, code="forbidden", detail="Not permitted to access jobs.")
    if can_read_job(role_code=role_code, user_id=user_id, job=job):
        return
    # Hide admin-only / out-of-scope kinds from Analyst as 404 per owner decision.
    raise ProblemError(status=404, code="not_found", detail="Job not found.")


def enqueue_job(
    db: OrmSession,
    *,
    kind: str,
    payload: dict[str, Any] | None = None,
    scope_key: str | None = None,
    idempotency_key: str | None = None,
    priority: int = 100,
    max_attempts: int | None = None,
    run_after: datetime | None = None,
    created_by: int | None = None,
) -> Job:
    """Insert a job (idempotent on idempotency_key). Caller owns the transaction.

    Validates that ``kind`` is registered. Issues ``NOTIFY jobs_ready``.
    """
    if not is_registered_kind(kind):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Unknown job kind: {kind}",
        )
    now = utcnow()
    if idempotency_key:
        existing = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
        if existing is not None:
            return existing
    job = Job(
        kind=kind,
        payload=payload or {},
        scope_key=scope_key,
        idempotency_key=idempotency_key,
        priority=priority,
        status=JobStatus.QUEUED.value,
        attempts=0,
        max_attempts=max_attempts if max_attempts is not None else 3,
        run_after=run_after or now,
        created_by=created_by,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        # Idempotency race or active-scope conflict: return existing when possible.
        if idempotency_key:
            existing = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
            if existing is not None:
                return existing
        if scope_key:
            existing = db.scalar(
                select(Job).where(
                    Job.kind == kind,
                    Job.scope_key == scope_key,
                    Job.status.in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]),
                )
            )
            if existing is not None:
                return existing
        raise
    db.execute(text(f"NOTIFY {NOTIFY_CHANNEL}"))
    return job


def get_job_or_404(db: OrmSession, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise ProblemError(status=404, code="not_found", detail="Job not found.")
    return job


def request_cancel(db: OrmSession, job: Job) -> Job:
    """Apply cancel semantics (owner decision). Returns the (possibly updated) job.

    - queued -> cancelled immediately
    - running -> cancel_requested=true
    - cancelled -> idempotent 200 (no-op)
    - succeeded/failed -> 409 invalid_transition
    """
    now = utcnow()
    if job.status == JobStatus.CANCELLED.value:
        return job
    if job.status in {JobStatus.SUCCEEDED.value, JobStatus.FAILED.value}:
        raise ProblemError(
            status=409,
            code=CODE_INVALID_TRANSITION,
            detail=f"Cannot cancel a {job.status} job.",
        )
    if job.status == JobStatus.QUEUED.value:
        job.status = JobStatus.CANCELLED.value
        job.cancel_requested = True
        job.error = "cancelled"
        job.finished_at = now
        job.updated_at = now
        job.locked_by = None
        job.locked_at = None
    elif job.status == JobStatus.RUNNING.value:
        job.cancel_requested = True
        job.updated_at = now
    else:  # pragma: no cover - defensive
        raise ProblemError(
            status=409,
            code=CODE_INVALID_TRANSITION,
            detail=f"Cannot cancel a {job.status} job.",
        )
    db.flush()
    return job


def claim_next_job(db: OrmSession, *, worker_id: str, now: datetime | None = None) -> Job | None:
    """Claim one queued job with FOR UPDATE SKIP LOCKED."""
    now = now or utcnow()
    stmt = (
        select(Job)
        .where(Job.status == JobStatus.QUEUED.value, Job.run_after <= now)
        .order_by(Job.priority.asc(), Job.run_after.asc(), Job.id.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job: Job | None = db.scalar(stmt)
    if job is None:
        return None
    job.status = JobStatus.RUNNING.value
    job.locked_by = worker_id
    job.locked_at = now
    job.heartbeat_at = now
    job.started_at = job.started_at or now
    job.attempts = int(job.attempts) + 1
    job.updated_at = now
    db.flush()
    return job


def reclaim_stale_jobs(db: OrmSession, *, stale_seconds: float, now: datetime | None = None) -> int:
    """Reclaim stale running jobs. Returns number reclaimed."""
    now = now or utcnow()
    cutoff = now - timedelta(seconds=stale_seconds)
    stmt = (
        select(Job)
        .where(
            Job.status == JobStatus.RUNNING.value,
            or_(
                Job.heartbeat_at < cutoff,
                (Job.heartbeat_at.is_(None)) & (Job.locked_at < cutoff),
                (Job.heartbeat_at.is_(None))
                & (Job.locked_at.is_(None))
                & (Job.updated_at < cutoff),
            ),
        )
        .with_for_update(skip_locked=True)
    )
    jobs = list(db.scalars(stmt).all())
    for job in jobs:
        _requeue_or_fail(
            job,
            now=now,
            error="stale worker reclaim",
            respect_cancel=True,
        )
    if jobs:
        db.flush()
    return len(jobs)


def _requeue_or_fail(
    job: Job, *, now: datetime, error: str, respect_cancel: bool
) -> None:
    if respect_cancel and job.cancel_requested:
        job.status = JobStatus.CANCELLED.value
        job.error = "cancelled"
        job.finished_at = now
        job.updated_at = now
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
        return
    if job.attempts < job.max_attempts:
        job.status = JobStatus.QUEUED.value
        job.run_after = now + timedelta(seconds=backoff_seconds(job.attempts))
        job.error = sanitize_error(error)
        job.updated_at = now
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None
    else:
        job.status = JobStatus.FAILED.value
        job.error = sanitize_error(error)
        job.finished_at = now
        job.updated_at = now
        job.locked_by = None
        job.locked_at = None
        job.heartbeat_at = None


def mark_succeeded(db: OrmSession, job: Job, *, result: dict[str, Any] | None = None) -> None:
    now = utcnow()
    job.status = JobStatus.SUCCEEDED.value
    job.result = result
    job.progress_pct = 100
    job.error = None
    job.finished_at = now
    job.updated_at = now
    job.heartbeat_at = now
    job.locked_by = None
    job.locked_at = None
    db.flush()


def mark_cancelled(db: OrmSession, job: Job, *, error: str = "cancelled") -> None:
    now = utcnow()
    job.status = JobStatus.CANCELLED.value
    job.cancel_requested = True
    job.error = sanitize_error(error)
    job.finished_at = now
    job.updated_at = now
    job.locked_by = None
    job.locked_at = None
    job.heartbeat_at = None
    db.flush()


def mark_failed_or_requeue(db: OrmSession, job: Job, *, error: str) -> None:
    now = utcnow()
    _requeue_or_fail(job, now=now, error=error, respect_cancel=True)
    db.flush()


def heartbeat(db: OrmSession, job: Job, *, message: str | None = None) -> None:
    job.heartbeat_at = utcnow()
    job.updated_at = utcnow()
    if message is not None:
        job.progress_message = message[:500]
    db.flush()


def job_to_dict(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "scope_key": job.scope_key,
        "created_by": job.created_by,
    }
