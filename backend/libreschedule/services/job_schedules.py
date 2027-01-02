# SPDX-License-Identifier: Apache-2.0
"""Job schedule CRUD + dispatch (V06-S5)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.jobs import JobContext, enqueue_job, is_registered_kind, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models import Job, JobSchedule

logger = logging.getLogger("libreschedule.job_schedules")

SCHEDULE_KINDS: frozenset[str] = frozenset(
    {
        "forecast.run",
        "demand.generate",
        "reports.export",
        "schedule_audit.export",
        "notifications.digest",
        "schedule.auto_publish",
        "schedule.stale_draft_cleanup",
        "schedule.shift_reminders",
        "alerts.evaluate",
    }
)
MISFIRE_POLICIES: frozenset[str] = frozenset({"skip", "run_once"})
SCHEDULE_TYPES: frozenset[str] = frozenset({"cron", "interval"})
DISPATCH_LOCK_KEY = 90605001  # stable advisory lock key for scheduler tick


def utcnow() -> datetime:
    return datetime.now(UTC)


def _safe_zone(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid timezone.",
            errors=[{"field": "timezone", "code": "invalid_timezone", "message": str(exc)}],
        ) from exc


def _parse_field(field: str, *, min_v: int, max_v: int) -> set[int]:
    out: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise ValueError("empty cron field")
        step = 1
        if "/" in part:
            base, step_s = part.split("/", 1)
            step = int(step_s)
            if step <= 0:
                raise ValueError("step must be > 0")
        else:
            base = part
        if base == "*":
            start, end = min_v, max_v
        elif "-" in base:
            a, b = base.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = end = int(base)
        if start < min_v or end > max_v or start > end:
            raise ValueError("cron field out of range")
        for v in range(start, end + 1, step):
            out.add(v)
    if not out:
        raise ValueError("empty cron field")
    return out


def _parse_cron(expr: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="cron_expr must have 5 fields (min hour dom month dow).",
            errors=[{"field": "cron_expr", "code": "invalid_cron", "message": "expected 5 fields"}],
        )
    try:
        mins = _parse_field(parts[0], min_v=0, max_v=59)
        hours = _parse_field(parts[1], min_v=0, max_v=23)
        doms = _parse_field(parts[2], min_v=1, max_v=31)
        months = _parse_field(parts[3], min_v=1, max_v=12)
        # cron dow: 0=Sun..6=Sat (mapped from Python weekday below)
        dows = _parse_field(parts[4], min_v=0, max_v=6)
    except ValueError as exc:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid cron_expr.",
            errors=[{"field": "cron_expr", "code": "invalid_cron", "message": str(exc)}],
        ) from exc
    return mins, hours, doms, months, dows


def _cron_matches(
    dt: datetime, parsed: tuple[set[int], set[int], set[int], set[int], set[int]]
) -> bool:
    mins, hours, doms, months, dows = parsed
    # Python weekday(): Mon=0..Sun=6. Cron uses 0=Sun..6=Sat commonly.
    cron_dow = (dt.weekday() + 1) % 7  # Mon(0)->1 ... Sat(5)->6 Sun(6)->0
    return (
        dt.minute in mins
        and dt.hour in hours
        and dt.day in doms
        and dt.month in months
        and cron_dow in dows
    )


def next_cron_run(expr: str, tz: str, *, after: datetime) -> datetime:
    """Compute next cron fire time after `after` (inclusive of next minute)."""
    zone = _safe_zone(tz)
    parsed = _parse_cron(expr)  # validates
    base = after.astimezone(zone).replace(second=0, microsecond=0) + timedelta(minutes=1)
    # scan up to 366 days minute-by-minute worst case is cheap enough for admin schedules;
    # but to be safe, step by minute up to 370 days.
    limit = base + timedelta(days=370)
    cur = base
    while cur <= limit:
        if _cron_matches(cur, parsed):
            return cur.astimezone(UTC)
        cur += timedelta(minutes=1)
    raise ProblemError(
        status=422,
        code="validation_error",
        detail="cron_expr has no next occurrence within 370 days.",
        errors=[{"field": "cron_expr", "code": "invalid_cron", "message": "no next occurrence"}],
    )


def next_interval_run(interval_minutes: int, *, after: datetime) -> datetime:
    if interval_minutes <= 0:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="interval_minutes must be > 0.",
            errors=[{"field": "interval_minutes", "code": "invalid", "message": "must be > 0"}],
        )
    return after.astimezone(UTC) + timedelta(minutes=interval_minutes)


def compute_next_run(schedule: JobSchedule, *, after: datetime) -> datetime | None:
    if schedule.schedule_type == "interval":
        if not schedule.interval_minutes or schedule.interval_minutes <= 0:
            raise ProblemError(
                status=422, code="validation_error", detail="interval_minutes required."
            )
        return next_interval_run(int(schedule.interval_minutes), after=after)
    if schedule.schedule_type == "cron":
        if not schedule.cron_expr:
            raise ProblemError(status=422, code="validation_error", detail="cron_expr required.")
        return next_cron_run(schedule.cron_expr, schedule.timezone or "UTC", after=after)
    raise ProblemError(status=422, code="validation_error", detail="Invalid schedule_type.")


def validate_schedule_fields(
    *,
    kind: str,
    schedule_type: str,
    cron_expr: str | None,
    interval_minutes: int | None,
    timezone: str,
    misfire_policy: str,
) -> None:
    errors: list[dict[str, str]] = []
    if kind not in SCHEDULE_KINDS:
        errors.append(
            {
                "field": "kind",
                "code": "invalid_kind",
                "message": f"kind must be one of: {sorted(SCHEDULE_KINDS)}",
            }
        )
    if schedule_type not in SCHEDULE_TYPES:
        errors.append(
            {
                "field": "schedule_type",
                "code": "invalid",
                "message": "schedule_type must be cron or interval",
            }
        )
    if misfire_policy not in MISFIRE_POLICIES:
        errors.append(
            {
                "field": "misfire_policy",
                "code": "invalid",
                "message": "misfire_policy must be skip or run_once",
            }
        )
    # timezone validation
    try:
        _safe_zone(timezone)
    except ProblemError:
        errors.append(
            {"field": "timezone", "code": "invalid_timezone", "message": "invalid IANA timezone"}
        )
    if schedule_type == "cron":
        if not cron_expr:
            errors.append(
                {
                    "field": "cron_expr",
                    "code": "required",
                    "message": "cron_expr is required for cron schedules",
                }
            )
        else:
            try:
                _parse_cron(cron_expr)
            except ProblemError as exc:
                errors.extend(exc.errors or [])
    if schedule_type == "interval":
        if interval_minutes is None or int(interval_minutes) <= 0:
            errors.append(
                {
                    "field": "interval_minutes",
                    "code": "invalid",
                    "message": "interval_minutes must be > 0",
                }
            )
        if interval_minutes is not None and int(interval_minutes) > 60 * 24 * 366:
            errors.append(
                {
                    "field": "interval_minutes",
                    "code": "invalid",
                    "message": "interval_minutes too large",
                }
            )
    if errors:
        raise ProblemError(
            status=422, code="validation_error", detail="Invalid job schedule.", errors=errors
        )


def _ensure_registered_kind(kind: str) -> None:
    # ensure handlers are registered so enqueue_job accepts the kind
    from libreschedule.core.jobs import register_builtin_handlers as _reg

    _reg()
    if not is_registered_kind(kind):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Unsupported job kind: {kind}",
            errors=[
                {
                    "field": "kind",
                    "code": "unsupported_kind",
                    "message": "no handler registered",
                }
            ],
        )


def create_schedule(
    db: OrmSession, *, data: dict[str, Any], actor_user_id: int | None
) -> JobSchedule:
    validate_schedule_fields(
        kind=data["kind"],
        schedule_type=data["schedule_type"],
        cron_expr=data.get("cron_expr"),
        interval_minutes=data.get("interval_minutes"),
        timezone=data.get("timezone", "UTC"),
        misfire_policy=data.get("misfire_policy", "skip"),
    )
    _ensure_registered_kind(data["kind"])
    now = utcnow()
    sched = JobSchedule(
        name=data["name"],
        kind=data["kind"],
        schedule_type=data["schedule_type"],
        cron_expr=data.get("cron_expr"),
        interval_minutes=data.get("interval_minutes"),
        timezone=data.get("timezone", "UTC"),
        payload=data.get("payload") or {},
        misfire_policy=data.get("misfire_policy", "skip"),
        enabled=bool(data.get("enabled", True)),
        created_by=actor_user_id,
        created_at=now,
        updated_at=now,
    )
    sched.next_run_at = compute_next_run(sched, after=now) if sched.enabled else None
    db.add(sched)
    db.flush()
    return sched


def update_schedule(db: OrmSession, sched: JobSchedule, *, data: dict[str, Any]) -> JobSchedule:
    kind = data.get("kind", sched.kind)
    schedule_type = data.get("schedule_type", sched.schedule_type)
    cron_expr = data.get("cron_expr", sched.cron_expr)
    interval_minutes = data.get("interval_minutes", sched.interval_minutes)
    timezone = data.get("timezone", sched.timezone)
    misfire_policy = data.get("misfire_policy", sched.misfire_policy)
    validate_schedule_fields(
        kind=kind,
        schedule_type=schedule_type,
        cron_expr=cron_expr,
        interval_minutes=interval_minutes,
        timezone=timezone,
        misfire_policy=misfire_policy,
    )
    _ensure_registered_kind(kind)
    for field in (
        "name",
        "kind",
        "schedule_type",
        "cron_expr",
        "interval_minutes",
        "timezone",
        "payload",
        "misfire_policy",
        "enabled",
    ):
        if field in data and data[field] is not None:
            setattr(sched, field, data[field])
    if "enabled" in data:
        sched.enabled = bool(data["enabled"])
    if "payload" in data and data["payload"] is not None:
        sched.payload = data["payload"]
    sched.updated_at = utcnow()
    if sched.enabled:
        # recompute next run from now when spec/enabled changed
        sched.next_run_at = compute_next_run(sched, after=utcnow())
    else:
        sched.next_run_at = None
    db.flush()
    return sched


def get_schedule_or_404(db: OrmSession, schedule_id: int) -> JobSchedule:
    sched = db.get(JobSchedule, schedule_id)
    if sched is None:
        raise ProblemError(status=404, code="not_found", detail="Job schedule not found.")
    return sched


def run_now(db: OrmSession, sched: JobSchedule, *, actor_user_id: int | None) -> Job:
    _ensure_registered_kind(sched.kind)
    now = utcnow()
    slot = now.replace(microsecond=0)
    idempotency_key = f"job_schedule:{sched.id}:manual:{slot.isoformat()}"
    job = enqueue_job(
        db,
        kind=sched.kind,
        payload={**(sched.payload or {}), "_schedule_id": sched.id, "_trigger": "manual"},
        scope_key=f"job_schedule:{sched.id}",
        idempotency_key=idempotency_key,
        created_by=actor_user_id,
    )
    sched.last_job_id = job.id
    sched.last_status = job.status
    sched.last_run_at = now
    sched.updated_at = now
    db.flush()
    return job


def _slot_key(sched: JobSchedule, slot: datetime) -> str:
    slot_s = slot.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return f"job_schedule:{sched.id}:slot:{slot_s}"


def _advance_after_dispatch(sched: JobSchedule, *, slot: datetime, now: datetime) -> None:
    if sched.schedule_type == "interval":
        # advance from slot
        sched.next_run_at = compute_next_run(sched, after=slot)
    else:
        # cron: next after slot
        sched.next_run_at = compute_next_run(sched, after=slot)
    if sched.misfire_policy == "skip" and sched.next_run_at is not None and sched.next_run_at < now:
        # skip missed windows, jump to next future slot after now
        sched.next_run_at = compute_next_run(sched, after=now)


def dispatch_due_schedules(
    db: OrmSession, *, worker_id: str, now: datetime | None = None, limit: int = 20
) -> int:
    """Dispatch due schedules. Idempotent via job idempotency_key.

    Uses a transaction advisory lock so only one dispatcher runs at a time.
    """
    now = now or utcnow()
    # single active dispatcher claim/lease
    got = db.execute(
        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": DISPATCH_LOCK_KEY}
    ).scalar()
    if not got:
        return 0

    stmt = (
        select(JobSchedule)
        .where(
            JobSchedule.enabled.is_(True),
            JobSchedule.next_run_at.is_not(None),
            JobSchedule.next_run_at <= now,
        )
        .order_by(JobSchedule.next_run_at.asc(), JobSchedule.id.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    schedules = list(db.scalars(stmt).all())
    dispatched = 0
    for sched in schedules:
        try:
            _ensure_registered_kind(sched.kind)
            slot = sched.next_run_at or now
            slot = slot.astimezone(UTC).replace(second=0, microsecond=0)
            # misfire
            if (
                sched.next_run_at is not None
                and sched.next_run_at < now - timedelta(minutes=1)
                and sched.misfire_policy == "skip"
            ):
                # advance without dispatching missed slot
                sched.last_status = "skipped_misfire"
                sched.last_error = None
                _advance_after_dispatch(sched, slot=now, now=now)
                sched.updated_at = now
                continue
            # run_once: dispatch one job for the missed slot, then advance to future
            idempotency_key = _slot_key(sched, slot)
            job = enqueue_job(
                db,
                kind=sched.kind,
                payload={
                    **(sched.payload or {}),
                    "_schedule_id": sched.id,
                    "_trigger": "schedule",
                    "_slot": slot.isoformat(),
                },
                scope_key=f"job_schedule:{sched.id}",
                idempotency_key=idempotency_key,
                created_by=sched.created_by,
            )
            sched.last_job_id = job.id
            sched.last_status = job.status
            sched.last_run_at = now
            sched.last_dispatched_slot = slot
            sched.last_error = None
            _advance_after_dispatch(sched, slot=slot, now=now)
            sched.locked_by = worker_id
            sched.locked_until = None
            sched.updated_at = now
            dispatched += 1
        except Exception as exc:
            logger.warning(
                "job_schedule_dispatch_failed",
                extra={"schedule_id": sched.id, "error": str(exc)},
            )
            sched.last_status = "dispatch_error"
            sched.last_error = str(exc)[:500]
            # push forward to avoid tight loop
            try:
                sched.next_run_at = compute_next_run(sched, after=now)
            except Exception:
                sched.next_run_at = now + timedelta(minutes=5)
            sched.updated_at = now
    if schedules:
        db.flush()
    return dispatched


# ---------------------------------------------------------------------------
# Event trigger hook points (V06-S5, feature-flagged/off by default)
# ---------------------------------------------------------------------------


def maybe_trigger_demand_import_forecast(db: OrmSession, *, batch: Any) -> None:
    """Optional hook: demand-import-complete -> forecast.run (feature-flagged)."""
    import os

    flag = os.getenv("AUTOMATION_TRIGGER_DEMAND_IMPORT_FORECAST", "false").lower()
    if flag not in {"1", "true", "yes"}:
        return
    btype = getattr(batch, "type", None)
    if btype != "demand_history":
        return
    result_obj = getattr(batch, "result", None)
    payload = result_obj.get("commit") if isinstance(result_obj, dict) else None
    # Best-effort: only trigger when commit succeeded.
    if isinstance(payload, dict) and payload.get("ok") is False:
        return
    # Enqueue forecast.run if a schedule-like payload is not available; use minimal payload.
    # Requires site_id in batch.meta/result; otherwise no-op.
    meta_obj = getattr(batch, "meta", None)
    meta: dict[str, Any] = meta_obj if isinstance(meta_obj, dict) else {}
    site_id = meta.get("site_id") or getattr(batch, "site_id", None)
    if site_id is None:
        return
    try:
        with db.begin_nested():
            from libreschedule.core.jobs import register_builtin_handlers as _reg

            _reg()
            enqueue_job(
                db,
                kind="forecast.run",
                payload={"site_id": int(site_id), "_trigger": "demand_import_complete"},
                scope_key=f"forecast.run:site:{int(site_id)}",
                idempotency_key=f"trigger:demand_import:{getattr(batch, 'id', 'unknown')}:forecast",
                created_by=getattr(batch, "created_by", None),
            )
            db.flush()
    except Exception:
        logger.warning("demand_import_forecast_trigger_failed", exc_info=True)


# ---------------------------------------------------------------------------
# Handlers for scheduleable kinds (hook points)
# ---------------------------------------------------------------------------


def _handle_demand_generate(ctx: JobContext, job: Job) -> dict[str, Any]:
    from libreschedule.services.demand import generate_intervals_from_daily

    payload = job.payload or {}
    required = ["site_id", "team_id", "date_from", "date_to"]
    missing = [k for k in required if payload.get(k) is None]
    if missing:
        raise ValueError(f"missing required payload fields: {missing}")
    ctx.set_progress(5, "generating demand intervals")
    from datetime import date as _date

    df = payload["date_from"]
    dt = payload["date_to"]
    date_from = _date.fromisoformat(df) if isinstance(df, str) else df
    date_to = _date.fromisoformat(dt) if isinstance(dt, str) else dt
    result = generate_intervals_from_daily(
        ctx.db,
        site_id=int(payload["site_id"]),
        team_id=int(payload["team_id"]),
        date_from=date_from,
        date_to=date_to,
        interval_minutes=int(payload.get("interval_minutes", 60)),
        actor_user_id=job.created_by,
        source=str(payload.get("source", "generated")),
        dry_run=bool(payload.get("dry_run", False)),
    )
    ctx.set_progress(100, "demand generation complete")
    return {"ok": True, **result}


def _handle_reports_export(ctx: JobContext, job: Job) -> dict[str, Any]:
    from libreschedule.models.report_run import ReportRun
    from libreschedule.services.report_runs import (
        create_report_run,
        execute_report_run,
        fail_report_run,
        normalize_kind,
    )

    payload = job.payload or {}
    kind_raw = str(payload.get("kind") or payload.get("report_kind") or "").strip()
    if not kind_raw:
        raise ValueError("missing required payload field: kind")
    kind = normalize_kind(kind_raw)
    ctx.set_progress(5, "generating report export")
    filters = {
        "site_id": payload.get("site_id"),
        "team_id": payload.get("team_id"),
        "date_from": payload.get("date_from"),
        "date_to": payload.get("date_to"),
    }
    existing = ctx.db.execute(
        select(ReportRun).where(ReportRun.job_id == job.id)
    ).scalar_one_or_none()
    run = existing or create_report_run(
        ctx.db, kind=kind, filters=filters, created_by=job.created_by, job_id=job.id
    )
    try:
        run = execute_report_run(ctx.db, run=run)
    except Exception as exc:
        fail_report_run(ctx.db, run=run, error=str(exc))
        ctx.db.flush()
        raise
    ctx.db.flush()
    if job.created_by is not None:
        try:
            from libreschedule.services.notifications import notify

            notify(
                ctx.db,
                user_id=job.created_by,
                kind="report_ready",
                title="Scheduled report ready",
                body=(
                    f"Report '{run.kind}' is ready for download "
                    f"({run.row_count or 0} rows)."
                ),
                link="/reports",
                payload={
                    "kind": "report_ready",
                    "report_run_id": run.id,
                    "report_kind": run.kind,
                    "file_name": run.file_name,
                },
                send_email=True,
            )
            ctx.db.flush()
        except Exception:
            logger.warning("report_ready_notify_failed", exc_info=True)
    ctx.set_progress(100, "report export complete")
    return {
        "ok": True,
        "kind": run.kind,
        "filters": run.filters,
        "row_count": run.row_count,
        "sha256": run.sha256,
        "report_run_id": run.id,
        "file_name": run.file_name,
    }


def _parse_date_opt(value: Any) -> Any:
    from datetime import date as _date

    if value is None or value == "":
        return None
    return _date.fromisoformat(value) if isinstance(value, str) else value


def _handle_schedule_audit_export(ctx: JobContext, job: Job) -> dict[str, Any]:
    import csv
    import io
    import json
    from pathlib import Path

    from libreschedule.api.v1.schedule_audit import _build_query
    from libreschedule.config import get_settings
    from libreschedule.models import ScheduleEditAudit

    payload = job.payload or {}
    filters = {
        "schedule_id": payload.get("schedule_id"),
        "site_id": payload.get("site_id"),
        "week_start": _parse_date_opt(payload.get("week_start")),
        "assignment_id": payload.get("assignment_id"),
        "edit_date_from": _parse_date_opt(payload.get("edit_date_from")),
        "edit_date_to": _parse_date_opt(payload.get("edit_date_to")),
        "action": payload.get("action"),
        "actor_user_id": payload.get("actor_user_id"),
        "from_at": None,
        "to_at": None,
    }
    ctx.set_progress(5, "building schedule audit CSV")
    stmt = _build_query(**filters)
    rows: list[Any] = list(
        ctx.db.execute(stmt.order_by(ScheduleEditAudit.id.asc()).limit(50000)).all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "schedule_id",
            "site_id",
            "week_start",
            "assignment_id",
            "edit_date",
            "action",
            "actor_user_id",
            "actor_role",
            "actor_email",
            "reason",
            "ip",
            "request_id",
            "before",
            "after",
            "prev_hash",
            "entry_hash",
        ]
    )
    for row, email in rows:
        writer.writerow(
            [
                row.id,
                row.created_at.isoformat() if row.created_at else "",
                row.schedule_id or "",
                row.site_id or "",
                row.week_start.isoformat() if row.week_start else "",
                row.assignment_id or "",
                row.edit_date.isoformat() if row.edit_date else "",
                row.action,
                row.actor_user_id or "",
                row.actor_role or "",
                email or "",
                row.reason or "",
                str(row.ip) if row.ip is not None else "",
                row.request_id or "",
                json.dumps(row.before, sort_keys=True) if row.before is not None else "",
                json.dumps(row.after, sort_keys=True) if row.after is not None else "",
                row.prev_hash or "",
                row.entry_hash or "",
            ]
        )
    try:
        retention_days = max(1, min(3650, int(payload.get("retention_days") or 30)))
    except (TypeError, ValueError):
        retention_days = 30
    out_dir = Path(get_settings().data_dir) / "audit-exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    filename = f"schedule-audit-{stamp}-job{job.id}.csv"
    target = out_dir / filename
    target.write_text(buf.getvalue(), encoding="utf-8")
    cutoff = datetime.now(UTC).timestamp() - retention_days * 86400
    for existing in out_dir.glob("schedule-audit-*.csv"):
        try:
            if existing.stat().st_mtime < cutoff:
                existing.unlink()
        except OSError:
            logger.warning("audit_export_prune_failed", exc_info=True)
    ctx.set_progress(100, "schedule audit export complete")
    return {
        "ok": True,
        "rows": len(rows),
        "filename": filename,
        "retention_days": retention_days,
    }


def _handle_notifications_digest(ctx: JobContext, job: Job) -> dict[str, Any]:
    from libreschedule.services.digests import run_digest

    payload = job.payload or {}
    period = str(payload.get("period") or "daily")
    raw_user_ids = payload.get("user_ids")
    user_ids = (
        [int(v) for v in raw_user_ids] if isinstance(raw_user_ids, list) and raw_user_ids else None
    )
    ctx.set_progress(10, "building digest")
    result = run_digest(
        ctx.db,
        period=period,
        user_ids=user_ids,
        actor_user_id=job.created_by,
    )
    ctx.set_progress(100, "digest complete")
    return {"ok": True, **result}


def register_job_schedule_handlers() -> None:
    if not is_registered_kind("demand.generate"):
        register_handler("demand.generate", _handle_demand_generate)
    if not is_registered_kind("reports.export"):
        register_handler("reports.export", _handle_reports_export)
    if not is_registered_kind("schedule_audit.export"):
        register_handler("schedule_audit.export", _handle_schedule_audit_export)
    if not is_registered_kind("notifications.digest"):
        register_handler("notifications.digest", _handle_notifications_digest)
    from libreschedule.services.automation_recipes import (
        AUTO_PUBLISH_KIND,
        SHIFT_REMINDER_KIND,
        STALE_CLEANUP_KIND,
        run_auto_publish,
        run_shift_reminders,
        run_stale_draft_cleanup,
    )

    if not is_registered_kind(AUTO_PUBLISH_KIND):
        register_handler(AUTO_PUBLISH_KIND, run_auto_publish)
    if not is_registered_kind(STALE_CLEANUP_KIND):
        register_handler(STALE_CLEANUP_KIND, run_stale_draft_cleanup)
    if not is_registered_kind(SHIFT_REMINDER_KIND):
        register_handler(SHIFT_REMINDER_KIND, run_shift_reminders)
