# SPDX-License-Identifier: Apache-2.0
"""Approved time-off and availability enforcement for schedule edits (Phase 2)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.availability import (
    AvailabilityOverride,
    AvailabilityRule,
    RuleKind,
)
from libreschedule.models.org import ShiftTemplate
from libreschedule.models.time_off import PartialDay, TimeOffRequest, TimeOffStatus
from libreschedule.models.workforce import Employee


def _tmin(value: Any) -> int | None:
    if value is None:
        return None
    if hasattr(value, "hour"):
        return int(value.hour) * 60 + int(value.minute)
    text = str(value)
    parts = text.split(":")
    if len(parts) < 2:
        return None
    return int(parts[0]) * 60 + int(parts[1])


def _shift_window(tmpl: ShiftTemplate) -> tuple[int, int]:
    start = _tmin(tmpl.start_time) or 0
    duration = int(tmpl.duration_minutes or 0)
    return start, start + duration


def _time_off_blocks(partial_day: PartialDay, shift_start: int, shift_end: int) -> bool:
    if partial_day == PartialDay.FULL:
        return True
    if partial_day == PartialDay.AM:
        return shift_start < 13 * 60
    if partial_day == PartialDay.PM:
        return shift_end > 13 * 60
    return True


def _is_available(
    *,
    weekday_rules: list[AvailabilityRule],
    date_overrides: list[AvailabilityOverride],
    shift_start: int,
    shift_end: int,
) -> bool:
    def covers(ws: int | None, we: int | None) -> bool:
        if ws is None or we is None:
            return True
        return ws <= shift_start and shift_end <= we

    def overlaps(ws: int | None, we: int | None) -> bool:
        if ws is None or we is None:
            return True
        return shift_start < we and ws < shift_end

    if date_overrides:
        for ov in date_overrides:
            if ov.kind == RuleKind.UNAVAILABLE and overlaps(
                _tmin(ov.start_time), _tmin(ov.end_time)
            ):
                return False
        avail_ovs = [ov for ov in date_overrides if ov.kind == RuleKind.AVAILABLE]
        if avail_ovs:
            return any(covers(_tmin(ov.start_time), _tmin(ov.end_time)) for ov in avail_ovs)
        return True
    if not weekday_rules:
        return True
    for rule in weekday_rules:
        if rule.kind == RuleKind.UNAVAILABLE and overlaps(
            _tmin(rule.start_time), _tmin(rule.end_time)
        ):
            return False
    avail_rules = [rule for rule in weekday_rules if rule.kind == RuleKind.AVAILABLE]
    if avail_rules:
        return any(covers(_tmin(rule.start_time), _tmin(rule.end_time)) for rule in avail_rules)
    return True


def _time_str(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "strftime"):
        return str(value.strftime("%H:%M"))
    return str(value)[:5]


def check_assignment_rules(
    db: OrmSession,
    *,
    employee_id: int | None,
    shift_template_id: int,
    day: date,
) -> None:
    """Raise 409 if an assignment violates approved leave or availability."""
    if employee_id is None:
        return
    employee = db.get(Employee, employee_id)
    if employee is None or employee.archived_at is not None:
        return
    tmpl = db.get(ShiftTemplate, shift_template_id)
    if tmpl is None:
        return
    shift_start, shift_end = _shift_window(tmpl)
    time_off_reqs = list(
        db.scalars(
            select(TimeOffRequest).where(
                TimeOffRequest.employee_id == employee_id,
                TimeOffRequest.status == TimeOffStatus.APPROVED,
                TimeOffRequest.start_date <= day,
                TimeOffRequest.end_date >= day,
            )
        ).all()
    )
    for req in time_off_reqs:
        if _time_off_blocks(req.partial_day, shift_start, shift_end):
            raise ProblemError(
                status=409,
                code="time_off_conflict",
                detail=(
                    f"Employee has approved time off on {day.isoformat()} "
                    "that conflicts with this shift."
                ),
                errors=[
                    {
                        "field": "employee_id",
                        "code": "time_off_conflict",
                        "message": f"Approved time off on {day.isoformat()}",
                        "date": day.isoformat(),
                        "employee_id": employee_id,
                    }
                ],
            )
    rules = list(
        db.scalars(
            select(AvailabilityRule).where(
                AvailabilityRule.employee_id == employee_id,
                AvailabilityRule.weekday == day.isoweekday(),
            )
        ).all()
    )
    overrides = list(
        db.scalars(
            select(AvailabilityOverride).where(
                AvailabilityOverride.employee_id == employee_id,
                AvailabilityOverride.date == day,
            )
        ).all()
    )
    if not _is_available(
        weekday_rules=rules,
        date_overrides=overrides,
        shift_start=shift_start,
        shift_end=shift_end,
    ):
        raise ProblemError(
            status=409,
            code="availability_conflict",
            detail=(f"Assignment falls outside the employee's availability on {day.isoformat()}."),
            errors=[
                {
                    "field": "employee_id",
                    "code": "availability_conflict",
                    "message": f"Unavailable on {day.isoformat()}",
                    "date": day.isoformat(),
                    "employee_id": employee_id,
                }
            ],
        )


def week_rules_payload(
    db: OrmSession,
    *,
    employee_ids: list[int],
    week_start: date,
    week_end: date,
) -> dict[str, list[dict[str, Any]]]:
    """Return approved leave and availability data needed to render editor badges."""
    if not employee_ids:
        return {"time_off": [], "availability_rules": [], "availability_overrides": []}
    leave_rows = list(
        db.scalars(
            select(TimeOffRequest)
            .where(
                TimeOffRequest.employee_id.in_(employee_ids),
                TimeOffRequest.status == TimeOffStatus.APPROVED,
                TimeOffRequest.start_date <= week_end,
                TimeOffRequest.end_date >= week_start,
            )
            .order_by(TimeOffRequest.start_date.asc(), TimeOffRequest.id.asc())
        ).all()
    )
    rules = list(
        db.scalars(
            select(AvailabilityRule)
            .where(AvailabilityRule.employee_id.in_(employee_ids))
            .order_by(AvailabilityRule.employee_id.asc(), AvailabilityRule.weekday.asc())
        ).all()
    )
    overrides = list(
        db.scalars(
            select(AvailabilityOverride)
            .where(
                AvailabilityOverride.employee_id.in_(employee_ids),
                AvailabilityOverride.date >= week_start,
                AvailabilityOverride.date <= week_end,
            )
            .order_by(AvailabilityOverride.employee_id.asc(), AvailabilityOverride.date.asc())
        ).all()
    )
    return {
        "time_off": [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "start_date": r.start_date,
                "end_date": r.end_date,
                "partial_day": r.partial_day.value
                if hasattr(r.partial_day, "value")
                else str(r.partial_day),
            }
            for r in leave_rows
        ],
        "availability_rules": [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "weekday": r.weekday,
                "kind": r.kind.value if hasattr(r.kind, "value") else str(r.kind),
                "start_time": _time_str(r.start_time),
                "end_time": _time_str(r.end_time),
            }
            for r in rules
        ],
        "availability_overrides": [
            {
                "id": o.id,
                "employee_id": o.employee_id,
                "date": o.date,
                "kind": o.kind.value if hasattr(o.kind, "value") else str(o.kind),
                "start_time": _time_str(o.start_time),
                "end_time": _time_str(o.end_time),
            }
            for o in overrides
        ],
    }
