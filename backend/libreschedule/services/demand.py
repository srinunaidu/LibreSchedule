# SPDX-License-Identifier: Apache-2.0
"""Demand history service (B14): validation, upsert, copy-week, retention purge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.jobs import JobContext, enqueue_job, is_registered_kind, register_handler
from libreschedule.errors import ProblemError
from libreschedule.models import DemandHistory, DemandHistoryInterval, JobRole, ShiftBlock, Team

DEMAND_PURGE_KIND = "demand.purge_history"
DEMAND_PURGE_SCOPE_PREFIX = "demand.purge_history"
RETENTION_YEARS = 3
HEADCOUNT_MIN = 0
HEADCOUNT_MAX = 1000
INTERVAL_MINUTES_ALLOWED = {30, 60}
INTERVAL_SOURCE_ALLOWED = {"manual", "import", "generated"}


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class DemandGrain:
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date
    required_headcount: int


def _iso_week_start(d: date) -> date:
    # ISO week starts Monday
    return d - timedelta(days=d.isoweekday() - 1)


def validate_headcount(value: int, *, field: str = "required_headcount") -> None:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value < HEADCOUNT_MIN
        or value > HEADCOUNT_MAX
    ):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid demand row.",
            errors=[
                {
                    "field": field,
                    "code": "out_of_range",
                    "message": f"must be an integer between {HEADCOUNT_MIN} and {HEADCOUNT_MAX}",
                }
            ],
        )


def _get_team(db: OrmSession, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise ProblemError(status=404, code="not_found", detail="Team not found.")
    return team


def _get_role(db: OrmSession, job_role_id: int) -> JobRole:
    role = db.get(JobRole, job_role_id)
    if role is None:
        raise ProblemError(status=404, code="not_found", detail="Job role not found.")
    return role


def _get_block(db: OrmSession, shift_block_id: int) -> ShiftBlock:
    block = db.get(ShiftBlock, shift_block_id)
    if block is None:
        raise ProblemError(status=404, code="not_found", detail="Shift block not found.")
    return block


def resolve_and_validate_grain(
    db: OrmSession,
    *,
    team_id: int,
    job_role_id: int,
    shift_block_id: int,
    demand_date: date,
    required_headcount: int,
    expected_site_id: int | None = None,
) -> tuple[Team, JobRole, ShiftBlock]:
    validate_headcount(required_headcount)
    team = _get_team(db, team_id)
    _get_role(db, job_role_id)
    block = _get_block(db, shift_block_id)
    if team.site_id != block.site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team and shift block must belong to the same site.",
            errors=[
                {
                    "field": "shift_block_id",
                    "code": "site_mismatch",
                    "message": "shift block site does not match team site",
                }
            ],
        )
    if expected_site_id is not None and team.site_id != expected_site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Demand row does not belong to the requested site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match requested site",
                }
            ],
        )
    return team, _get_role(db, job_role_id), block


def _grain_key(g: DemandGrain) -> tuple[int, int, int, date]:
    return (g.team_id, g.job_role_id, g.shift_block_id, g.date)


def validate_no_duplicate_grains(grains: list[DemandGrain]) -> None:
    seen: set[tuple[int, int, int, date]] = set()
    dupes: list[dict[str, Any]] = []
    for i, g in enumerate(grains):
        k = _grain_key(g)
        if k in seen:
            dupes.append(
                {
                    "index": i,
                    "code": "duplicate_grain",
                    "message": "duplicate demand grain in payload",
                    "grain": {
                        "team_id": g.team_id,
                        "job_role_id": g.job_role_id,
                        "shift_block_id": g.shift_block_id,
                        "date": g.date.isoformat(),
                    },
                }
            )
        seen.add(k)
    if dupes:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Duplicate demand grains in payload.",
            errors=dupes,
        )


def upsert_rows(
    db: OrmSession,
    *,
    grains: list[DemandGrain],
    source: str,
    updated_by: int | None,
    expected_site_id: int | None = None,
) -> dict[str, Any]:
    if source not in {"manual", "import"}:
        raise ValueError("invalid source")
    if not grains:
        return {"created": 0, "updated": 0, "skipped": 0, "total": 0}
    validate_no_duplicate_grains(grains)

    # validate all rows before writes (atomic/batch-safe)
    for g in grains:
        resolve_and_validate_grain(
            db,
            team_id=g.team_id,
            job_role_id=g.job_role_id,
            shift_block_id=g.shift_block_id,
            demand_date=g.date,
            required_headcount=g.required_headcount,
            expected_site_id=expected_site_id,
        )

    now = utcnow()
    keys = [_grain_key(g) for g in grains]
    # Find existing for counts (before upsert).
    existing_rows = list(
        db.scalars(
            select(DemandHistory).where(
                DemandHistory.team_id.in_([k[0] for k in keys]),
                DemandHistory.job_role_id.in_([k[1] for k in keys]),
                DemandHistory.shift_block_id.in_([k[2] for k in keys]),
                DemandHistory.date.in_([k[3] for k in keys]),
            )
        ).all()
    )
    existing_map = {
        (r.team_id, r.job_role_id, r.shift_block_id, r.date): r for r in existing_rows
    }

    created = 0
    updated = 0
    skipped = 0
    for g in grains:
        k = _grain_key(g)
        ex = existing_map.get(k)
        if ex is None:
            created += 1
        elif ex.required_headcount == g.required_headcount and ex.source == source:
            # idempotent no-op when same effective value/source
            skipped += 1
        else:
            updated += 1

    stmt = insert(DemandHistory).values(
        [
            {
                "team_id": g.team_id,
                "job_role_id": g.job_role_id,
                "shift_block_id": g.shift_block_id,
                "date": g.date,
                "required_headcount": g.required_headcount,
                "source": source,
                "updated_by": updated_by,
                "updated_at": now,
            }
            for g in grains
        ]
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_demand_history_grain",
        set_={
            "required_headcount": stmt.excluded.required_headcount,
            "source": stmt.excluded.source,
            "updated_by": stmt.excluded.updated_by,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    db.execute(stmt)
    db.flush()
    return {"created": created, "updated": updated, "skipped": skipped, "total": len(grains)}


def copy_week(
    db: OrmSession,
    *,
    site_id: int,
    team_id: int,
    source_week_start: date,
    target_week_start: date,
    actor_user_id: int | None,
) -> dict[str, Any]:
    src_start = _iso_week_start(source_week_start)
    tgt_start = _iso_week_start(target_week_start)
    if src_start != source_week_start or tgt_start != target_week_start:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Week start must be an ISO week Monday.",
            errors=[
                {
                    "field": "source_week_start",
                    "code": "invalid_week_start",
                    "message": "must be an ISO week Monday (YYYY-MM-DD)",
                }
            ],
        )
    if src_start == tgt_start:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Target week must differ from source week.",
            errors=[
                {
                    "field": "target_week_start",
                    "code": "same_week",
                    "message": "target week must differ from source week",
                }
            ],
        )

    team = _get_team(db, team_id)
    if team.site_id != site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team does not belong to the requested site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match requested site",
                }
            ],
        )

    src_end = src_start + timedelta(days=6)
    source_rows = list(
        db.scalars(
            select(DemandHistory)
            .join(ShiftBlock, ShiftBlock.id == DemandHistory.shift_block_id)
            .where(
                DemandHistory.team_id == team_id,
                DemandHistory.date >= src_start,
                DemandHistory.date <= src_end,
                ShiftBlock.site_id == site_id,
            )
            .order_by(DemandHistory.date, DemandHistory.job_role_id, DemandHistory.shift_block_id)
        ).all()
    )
    if not source_rows:
        return {
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "total": 0,
            "source_week_start": src_start.isoformat(),
            "target_week_start": tgt_start.isoformat(),
        }

    grains: list[DemandGrain] = []
    for row in source_rows:
        delta = (row.date - src_start).days
        grains.append(
            DemandGrain(
                team_id=row.team_id,
                job_role_id=row.job_role_id,
                shift_block_id=row.shift_block_id,
                date=tgt_start + timedelta(days=delta),
                required_headcount=row.required_headcount,
            )
        )
    result = upsert_rows(
        db,
        grains=grains,
        source="manual",
        updated_by=actor_user_id,
        expected_site_id=site_id,
    )
    result["source_week_start"] = src_start.isoformat()
    result["target_week_start"] = tgt_start.isoformat()
    return result


@dataclass(frozen=True)
class DemandIntervalGrain:
    team_id: int
    job_role_id: int
    shift_block_id: int
    date: date
    interval_start_minutes: int
    required_headcount: int


def validate_interval_start(value: int, *, field: str = "interval_start_minutes") -> None:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value < 0
        or value >= 1440
        or value % 30 != 0
    ):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid interval start.",
            errors=[
                {
                    "field": field,
                    "code": "invalid_interval_start",
                    "message": (
                        "must be an integer minute offset in [0, 1440) aligned to 30 minutes"
                    ),
                }
            ],
        )


def validate_interval_minutes(value: int, *, field: str = "interval_minutes") -> None:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value not in INTERVAL_MINUTES_ALLOWED
    ):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid interval size.",
            errors=[
                {
                    "field": field,
                    "code": "invalid_interval_minutes",
                    "message": "interval_minutes must be one of: 30, 60",
                }
            ],
        )


def _interval_grain_key(g: DemandIntervalGrain) -> tuple[int, int, int, date, int]:
    return (g.team_id, g.job_role_id, g.shift_block_id, g.date, g.interval_start_minutes)


def validate_no_duplicate_interval_grains(grains: list[DemandIntervalGrain]) -> None:
    seen: set[tuple[int, int, int, date, int]] = set()
    dupes: list[dict[str, Any]] = []
    for i, g in enumerate(grains):
        k = _interval_grain_key(g)
        if k in seen:
            dupes.append(
                {
                    "index": i,
                    "code": "duplicate_grain",
                    "message": "duplicate demand interval grain in payload",
                    "grain": {
                        "team_id": g.team_id,
                        "job_role_id": g.job_role_id,
                        "shift_block_id": g.shift_block_id,
                        "date": g.date.isoformat(),
                        "interval_start_minutes": g.interval_start_minutes,
                    },
                }
            )
        seen.add(k)
    if dupes:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Duplicate demand interval grains in payload.",
            errors=dupes,
        )


def resolve_and_validate_interval_grain(
    db: OrmSession,
    *,
    team_id: int,
    job_role_id: int,
    shift_block_id: int,
    demand_date: date,
    interval_start_minutes: int,
    required_headcount: int,
    expected_site_id: int | None = None,
) -> tuple[Team, JobRole, ShiftBlock]:
    validate_headcount(required_headcount)
    validate_interval_start(interval_start_minutes)
    team = _get_team(db, team_id)
    role = _get_role(db, job_role_id)
    block = _get_block(db, shift_block_id)
    if team.site_id != block.site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team and shift block must belong to the same site.",
            errors=[
                {
                    "field": "shift_block_id",
                    "code": "site_mismatch",
                    "message": "shift block site does not match team site",
                }
            ],
        )
    if expected_site_id is not None and team.site_id != expected_site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Demand row does not belong to the requested site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match requested site",
                }
            ],
        )
    return team, role, block


def upsert_interval_rows(
    db: OrmSession,
    *,
    grains: list[DemandIntervalGrain],
    source: str,
    updated_by: int | None,
    expected_site_id: int | None = None,
) -> dict[str, Any]:
    if source not in INTERVAL_SOURCE_ALLOWED:
        raise ValueError("invalid source")
    if not grains:
        return {"created": 0, "updated": 0, "skipped": 0, "total": 0}
    validate_no_duplicate_interval_grains(grains)

    for g in grains:
        resolve_and_validate_interval_grain(
            db,
            team_id=g.team_id,
            job_role_id=g.job_role_id,
            shift_block_id=g.shift_block_id,
            demand_date=g.date,
            interval_start_minutes=g.interval_start_minutes,
            required_headcount=g.required_headcount,
            expected_site_id=expected_site_id,
        )

    now = utcnow()
    keys = [_interval_grain_key(g) for g in grains]
    existing_rows = list(
        db.scalars(
            select(DemandHistoryInterval).where(
                DemandHistoryInterval.team_id.in_([k[0] for k in keys]),
                DemandHistoryInterval.job_role_id.in_([k[1] for k in keys]),
                DemandHistoryInterval.shift_block_id.in_([k[2] for k in keys]),
                DemandHistoryInterval.date.in_([k[3] for k in keys]),
                DemandHistoryInterval.interval_start_minutes.in_([k[4] for k in keys]),
            )
        ).all()
    )
    existing_map = {
        (r.team_id, r.job_role_id, r.shift_block_id, r.date, r.interval_start_minutes): r
        for r in existing_rows
    }

    created = 0
    updated = 0
    skipped = 0
    for g in grains:
        k = _interval_grain_key(g)
        ex = existing_map.get(k)
        if ex is None:
            created += 1
        elif ex.required_headcount == g.required_headcount and ex.source == source:
            skipped += 1
        else:
            updated += 1

    stmt = insert(DemandHistoryInterval).values(
        [
            {
                "team_id": g.team_id,
                "job_role_id": g.job_role_id,
                "shift_block_id": g.shift_block_id,
                "date": g.date,
                "interval_start_minutes": g.interval_start_minutes,
                "required_headcount": g.required_headcount,
                "source": source,
                "updated_by": updated_by,
                "updated_at": now,
            }
            for g in grains
        ]
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_demand_history_intervals_grain",
        set_={
            "required_headcount": stmt.excluded.required_headcount,
            "source": stmt.excluded.source,
            "updated_by": stmt.excluded.updated_by,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    db.execute(stmt)
    db.flush()
    return {"created": created, "updated": updated, "skipped": skipped, "total": len(grains)}


def _minutes_of_day(t: Any) -> int:
    return int(t.hour) * 60 + int(t.minute)


def shift_block_interval_starts(block: ShiftBlock, interval_minutes: int) -> list[int]:
    """Return interval start minutes within the shift block window (deterministic).

    The window is [window_start, window_end) in minutes. If end <= start, the block
    is treated as crossing midnight and spans to end-of-day + end. Intervals are
    emitted only when they fall on the configured interval grid and start within the window.
    """
    validate_interval_minutes(interval_minutes)
    start = _minutes_of_day(block.window_start)
    end = _minutes_of_day(block.window_end)
    if end <= start:
        end += 1440
    # align start up to interval grid
    aligned_start = ((start + interval_minutes - 1) // interval_minutes) * interval_minutes
    out: list[int] = []
    cur = aligned_start
    while cur < end:
        # normalize to 0..1439 for storage (cross-midnight tail)
        out.append(cur % 1440)
        cur += interval_minutes
    # stable, unique (cross-midnight could theoretically wrap oddly; guard)
    seen: set[int] = set()
    uniq: list[int] = []
    for m in out:
        if m not in seen:
            seen.add(m)
            uniq.append(m)
    return uniq


def generate_intervals_from_daily(
    db: OrmSession,
    *,
    site_id: int,
    team_id: int,
    date_from: date,
    date_to: date,
    interval_minutes: int = 60,
    actor_user_id: int | None,
    source: str = "generated",
    dry_run: bool = False,
) -> dict[str, Any]:
    validate_interval_minutes(interval_minutes)
    if date_to < date_from:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="date_to must be on or after date_from.",
            errors=[
                {
                    "field": "date_to",
                    "code": "invalid_range",
                    "message": "must be >= date_from",
                }
            ],
        )
    span_days = (date_to - date_from).days + 1
    if span_days > 366:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Date range too large.",
            errors=[
                {
                    "field": "date_to",
                    "code": "range_too_large",
                    "message": "max range is 366 days",
                }
            ],
        )

    team = _get_team(db, team_id)
    if team.site_id != site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team does not belong to the requested site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match requested site",
                }
            ],
        )

    daily_rows = list(
        db.scalars(
            select(DemandHistory)
            .join(ShiftBlock, ShiftBlock.id == DemandHistory.shift_block_id)
            .where(
                DemandHistory.team_id == team_id,
                DemandHistory.date >= date_from,
                DemandHistory.date <= date_to,
                ShiftBlock.site_id == site_id,
            )
            .order_by(DemandHistory.date, DemandHistory.job_role_id, DemandHistory.shift_block_id)
        ).all()
    )
    # Need blocks for window lookup (joined gives them but easier to map)
    block_ids = sorted({r.shift_block_id for r in daily_rows})
    blocks = {
        b.id: b
        for b in db.scalars(select(ShiftBlock).where(ShiftBlock.id.in_(block_ids))).all()
    } if block_ids else {}

    grains: list[DemandIntervalGrain] = []
    skipped_no_window: list[dict[str, Any]] = []
    for row in daily_rows:
        block = blocks.get(row.shift_block_id)
        if block is None:
            continue
        starts = shift_block_interval_starts(block, interval_minutes)
        if not starts:
            skipped_no_window.append(
                {
                    "shift_block_id": row.shift_block_id,
                    "date": row.date.isoformat(),
                    "reason": "no_interval_slots_in_window",
                }
            )
            continue
        for start_min in starts:
            # deterministic even split: replicate daily headcount across block intervals
            grains.append(
                DemandIntervalGrain(
                    team_id=row.team_id,
                    job_role_id=row.job_role_id,
                    shift_block_id=row.shift_block_id,
                    date=row.date,
                    interval_start_minutes=start_min,
                    required_headcount=row.required_headcount,
                )
            )

    if dry_run:
        # compute counts without writing
        if not grains:
            result = {"created": 0, "updated": 0, "skipped": 0, "total": 0}
        else:
            keys = [_interval_grain_key(g) for g in grains]
            existing_rows = list(
                db.scalars(
                    select(DemandHistoryInterval).where(
                        DemandHistoryInterval.team_id.in_([k[0] for k in keys]),
                        DemandHistoryInterval.job_role_id.in_([k[1] for k in keys]),
                        DemandHistoryInterval.shift_block_id.in_([k[2] for k in keys]),
                        DemandHistoryInterval.date.in_([k[3] for k in keys]),
                        DemandHistoryInterval.interval_start_minutes.in_([k[4] for k in keys]),
                    )
                ).all()
            )
            existing_map = {
                (r.team_id, r.job_role_id, r.shift_block_id, r.date, r.interval_start_minutes): r
                for r in existing_rows
            }
            created = updated = skipped = 0
            for g in grains:
                ex = existing_map.get(_interval_grain_key(g))
                if ex is None:
                    created += 1
                elif ex.required_headcount == g.required_headcount and ex.source == source:
                    skipped += 1
                else:
                    updated += 1
            result = {
                "created": created,
                "updated": updated,
                "skipped": skipped,
                "total": len(grains),
            }
    else:
        result = upsert_interval_rows(
            db,
            grains=grains,
            source=source,
            updated_by=actor_user_id,
            expected_site_id=site_id,
        )

    return {
        **result,
        "site_id": site_id,
        "team_id": team_id,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "interval_minutes": interval_minutes,
        "source_rows": len(daily_rows),
        "generated_rows": len(grains),
        "skipped_no_window": skipped_no_window,
        "dry_run": dry_run,
    }


def retention_cutoff(*, today: date | None = None) -> date:
    d = today or utcnow().date()
    # 3 calendar years
    try:
        return d.replace(year=d.year - RETENTION_YEARS)
    except ValueError:
        # Feb 29 -> Feb 28
        return d.replace(month=2, day=28, year=d.year - RETENTION_YEARS)


def purge_demand_history(
    db: OrmSession,
    *,
    today: date | None = None,
    dry_run: bool = False,
    batch_size: int = 1000,
) -> dict[str, Any]:
    cutoff = retention_cutoff(today=today)
    # Count rows eligible
    eligible = int(
        db.scalar(
            select(func.count()).select_from(DemandHistory).where(DemandHistory.date < cutoff)
        )
        or 0
    )
    deleted = 0
    if not dry_run and eligible > 0:
        # batch delete by ids for safety
        while True:
            ids = list(
                db.scalars(
                    select(DemandHistory.id)
                    .where(DemandHistory.date < cutoff)
                    .order_by(DemandHistory.id)
                    .limit(batch_size)
                ).all()
            )
            if not ids:
                break
            res = db.execute(delete(DemandHistory).where(DemandHistory.id.in_(ids)))
            # rowcount may be None on some DBAPIs; fall back to len(ids)
            rc = getattr(res, "rowcount", None)
            deleted += int(rc) if isinstance(rc, int) and rc >= 0 else len(ids)
            db.flush()
        db.flush()
    return {
        "ok": True,
        "dry_run": dry_run,
        "cutoff_date": cutoff.isoformat(),
        "eligible": eligible,
        "deleted": 0 if dry_run else deleted,
    }


def run_demand_purge_job(ctx: JobContext, job: Any) -> dict[str, Any]:
    payload = job.payload or {}
    dry_run = bool(payload.get("dry_run", False))
    batch_size = int(payload.get("batch_size", 1000))
    batch_size = max(1, min(batch_size, 5000))
    ctx.set_progress(5, "purging old demand history")
    result = purge_demand_history(ctx.db, dry_run=dry_run, batch_size=batch_size)
    ctx.set_progress(100, "demand purge complete")
    return result


def register_demand_handlers() -> None:
    if not is_registered_kind(DEMAND_PURGE_KIND):
        register_handler(DEMAND_PURGE_KIND, run_demand_purge_job)


def enqueue_demand_purge(
    db: OrmSession,
    *,
    created_by: int | None,
    dry_run: bool = False,
    batch_size: int = 1000,
    manual: bool = False,
    now: datetime | None = None,
) -> Any:
    register_demand_handlers()
    now = now or utcnow()
    if manual:
        scope = f"{DEMAND_PURGE_SCOPE_PREFIX}:manual:{now.strftime('%Y%m%d%H%M%S%f')}"
        idempotency_key = None
    else:
        day = now.strftime("%Y-%m-%d")
        scope = f"{DEMAND_PURGE_SCOPE_PREFIX}:daily:{day}"
        idempotency_key = scope
    return enqueue_job(
        db,
        kind=DEMAND_PURGE_KIND,
        payload={
            "dry_run": bool(dry_run),
            "batch_size": int(batch_size),
            "trigger": "manual" if manual else "daily",
        },
        scope_key=scope,
        idempotency_key=idempotency_key,
        created_by=created_by,
    )


def enqueue_daily_demand_purge(db: OrmSession, *, now: datetime | None = None) -> Any:
    return enqueue_demand_purge(db, created_by=None, dry_run=False, manual=False, now=now)
