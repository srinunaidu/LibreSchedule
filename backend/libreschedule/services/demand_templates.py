# SPDX-License-Identifier: Apache-2.0
"""Demand template service (V06-S2): validation and apply."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models import DemandTemplate, DemandTemplateRow, JobRole, ShiftBlock, Team
from libreschedule.services.demand import (
    DemandGrain,
    DemandIntervalGrain,
    upsert_interval_rows,
    upsert_rows,
    validate_headcount,
    validate_interval_start,
)


@dataclass(frozen=True)
class TemplateRowInput:
    day_of_week: int
    job_role_id: int
    shift_block_id: int
    interval_start_minutes: int | None
    required_headcount: int


def _validate_day_of_week(value: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 6:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid template row.",
            errors=[
                {
                    "field": "day_of_week",
                    "code": "out_of_range",
                    "message": "day_of_week must be an integer 0..6 (0=Mon)",
                }
            ],
        )


def validate_no_duplicate_template_rows(rows: list[TemplateRowInput]) -> None:
    seen: set[tuple[int, int, int, int]] = set()
    dupes: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        key = (
            r.day_of_week,
            r.job_role_id,
            r.shift_block_id,
            r.interval_start_minutes if r.interval_start_minutes is not None else -1,
        )
        if key in seen:
            dupes.append(
                {
                    "index": i,
                    "code": "duplicate_grain",
                    "message": "duplicate template row grain",
                    "grain": {
                        "day_of_week": r.day_of_week,
                        "job_role_id": r.job_role_id,
                        "shift_block_id": r.shift_block_id,
                        "interval_start_minutes": r.interval_start_minutes,
                    },
                }
            )
        seen.add(key)
    if dupes:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Duplicate template rows.",
            errors=dupes,
        )


def validate_template_rows(
    db: OrmSession,
    *,
    site_id: int,
    team_id: int,
    rows: list[TemplateRowInput],
) -> None:
    validate_no_duplicate_template_rows(rows)
    team = db.get(Team, team_id)
    if team is None:
        raise ProblemError(status=404, code="not_found", detail="Team not found.")
    if team.site_id != site_id:
        raise ProblemError(
            status=400,
            code="site_mismatch",
            detail="Team does not belong to template site.",
            errors=[
                {
                    "field": "team_id",
                    "code": "site_mismatch",
                    "message": "team site does not match template site",
                }
            ],
        )
    for r in rows:
        _validate_day_of_week(r.day_of_week)
        validate_headcount(r.required_headcount)
        if r.interval_start_minutes is not None:
            validate_interval_start(r.interval_start_minutes)
        # validate refs and site consistency
        role = db.get(JobRole, r.job_role_id)
        if role is None:
            raise ProblemError(status=404, code="not_found", detail="Job role not found.")
        block = db.get(ShiftBlock, r.shift_block_id)
        if block is None:
            raise ProblemError(status=404, code="not_found", detail="Shift block not found.")
        if block.site_id != site_id:
            raise ProblemError(
                status=400,
                code="site_mismatch",
                detail="Shift block does not belong to template site.",
                errors=[
                    {
                        "field": "shift_block_id",
                        "code": "site_mismatch",
                        "message": "shift block site does not match template site",
                    }
                ],
            )
        # team/block same-site already implied by template site checks


def replace_template_rows(
    db: OrmSession,
    *,
    template: DemandTemplate,
    rows: list[TemplateRowInput],
) -> list[DemandTemplateRow]:
    validate_template_rows(db, site_id=template.site_id, team_id=template.team_id, rows=rows)
    # replace
    for existing in list(template.rows):
        db.delete(existing)
    db.flush()
    new_rows: list[DemandTemplateRow] = []
    for r in rows:
        row = DemandTemplateRow(
            template_id=template.id,
            day_of_week=r.day_of_week,
            job_role_id=r.job_role_id,
            shift_block_id=r.shift_block_id,
            interval_start_minutes=r.interval_start_minutes,
            required_headcount=r.required_headcount,
        )
        db.add(row)
        new_rows.append(row)
    db.flush()
    return new_rows


def apply_template(
    db: OrmSession,
    *,
    template: DemandTemplate,
    date_from: date,
    date_to: date,
    actor_user_id: int | None,
    dry_run: bool = False,
) -> dict[str, Any]:
    if date_to < date_from:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid date range.",
            errors=[
                {
                    "field": "date_to",
                    "code": "invalid_range",
                    "message": "date_to must be >= date_from",
                }
            ],
        )
    # limit range to avoid accidental huge expansion
    days = (date_to - date_from).days + 1
    if days > 366:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Date range too large.",
            errors=[
                {
                    "field": "date_to",
                    "code": "range_too_large",
                    "message": "date range must be <= 366 days",
                }
            ],
        )

    rows = list(
        db.scalars(
            select(DemandTemplateRow)
            .where(DemandTemplateRow.template_id == template.id)
            .order_by(DemandTemplateRow.id)
        ).all()
    )
    if not rows:
        return {
            "template_id": template.id,
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "dry_run": dry_run,
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "total": 0,
            "daily_rows": 0,
            "interval_rows": 0,
        }

    # Build grains by date
    daily_grains: list[DemandGrain] = []
    interval_grains: list[DemandIntervalGrain] = []
    d = date_from
    while d <= date_to:
        dow = d.weekday()  # Mon=0
        for r in rows:
            if r.day_of_week != dow:
                continue
            if r.interval_start_minutes is None:
                daily_grains.append(
                    DemandGrain(
                        team_id=template.team_id,
                        job_role_id=r.job_role_id,
                        shift_block_id=r.shift_block_id,
                        date=d,
                        required_headcount=r.required_headcount,
                    )
                )
            else:
                interval_grains.append(
                    DemandIntervalGrain(
                        team_id=template.team_id,
                        job_role_id=r.job_role_id,
                        shift_block_id=r.shift_block_id,
                        date=d,
                        interval_start_minutes=r.interval_start_minutes,
                        required_headcount=r.required_headcount,
                    )
                )
        d += timedelta(days=1)

    # dry run: compute counts without writing
    if dry_run:
        # count daily
        created = updated = skipped = 0
        from libreschedule.models import DemandHistory, DemandHistoryInterval

        # daily
        if daily_grains:
            existing = list(
                db.scalars(
                    select(DemandHistory).where(
                        DemandHistory.team_id == template.team_id,
                        DemandHistory.date >= date_from,
                        DemandHistory.date <= date_to,
                    )
                ).all()
            )
            exmap = {(r.team_id, r.job_role_id, r.shift_block_id, r.date): r for r in existing}
            for g in daily_grains:
                ex = exmap.get((g.team_id, g.job_role_id, g.shift_block_id, g.date))
                if ex is None:
                    created += 1
                elif ex.required_headcount != g.required_headcount or ex.source != "import":
                    updated += 1
                else:
                    skipped += 1
        # interval
        if interval_grains:
            existing_i = list(
                db.scalars(
                    select(DemandHistoryInterval).where(
                        DemandHistoryInterval.team_id == template.team_id,
                        DemandHistoryInterval.date >= date_from,
                        DemandHistoryInterval.date <= date_to,
                    )
                ).all()
            )
            exmap_i = {
                (r.team_id, r.job_role_id, r.shift_block_id, r.date, r.interval_start_minutes): r
                for r in existing_i
            }
            for ig in interval_grains:
                exi = exmap_i.get(
                    (
                        ig.team_id,
                        ig.job_role_id,
                        ig.shift_block_id,
                        ig.date,
                        ig.interval_start_minutes,
                    )
                )
                if exi is None:
                    created += 1
                elif exi.required_headcount != ig.required_headcount or exi.source != "import":
                    updated += 1
                else:
                    skipped += 1
        total = len(daily_grains) + len(interval_grains)
        return {
            "template_id": template.id,
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
            "dry_run": True,
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "total": total,
            "daily_rows": len(daily_grains),
            "interval_rows": len(interval_grains),
        }

    created = updated = skipped = 0
    if daily_grains:
        res = upsert_rows(
            db,
            grains=daily_grains,
            source="import",
            updated_by=actor_user_id,
            expected_site_id=template.site_id,
        )
        created += int(res["created"])
        updated += int(res["updated"])
        skipped += int(res["skipped"])
    if interval_grains:
        res = upsert_interval_rows(
            db,
            grains=interval_grains,
            source="import",
            updated_by=actor_user_id,
            expected_site_id=template.site_id,
        )
        created += int(res["created"])
        updated += int(res["updated"])
        skipped += int(res["skipped"])

    return {
        "template_id": template.id,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "dry_run": False,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "total": len(daily_grains) + len(interval_grains),
        "daily_rows": len(daily_grains),
        "interval_rows": len(interval_grains),
    }
