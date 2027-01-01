# SPDX-License-Identifier: Apache-2.0
"""Availability rules/overrides endpoints (B08)."""

from __future__ import annotations

from datetime import date as dt_date
from datetime import datetime, time
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.core.audit import write_audit
from libreschedule.errors import ProblemError
from libreschedule.models.availability import AvailabilityOverride, AvailabilityRule
from libreschedule.services.availability import (
    ensure_employee,
    validate_override_no_overlap,
    validate_rule_kind,
    validate_rule_no_overlap,
    validate_weekday,
    validate_window,
)

router = APIRouter(tags=["availability"])


class AvailabilityRuleIn(BaseModel):
    weekday: int = Field(ge=1, le=7)
    kind: str
    start_time: time | None = None
    end_time: time | None = None


class AvailabilityRulePatch(BaseModel):
    weekday: int | None = Field(default=None, ge=1, le=7)
    kind: str | None = None
    start_time: time | None = None
    end_time: time | None = None
    # Use explicit sentinel via model_fields_set for nullable time updates.
    model_config = ConfigDict(extra="forbid")


class AvailabilityRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    weekday: int
    kind: str
    start_time: time | None
    end_time: time | None


class AvailabilityOverrideIn(BaseModel):
    date: dt_date
    kind: str
    start_time: time | None = None
    end_time: time | None = None
    note: str | None = Field(default=None, max_length=2000)


class AvailabilityOverridePatch(BaseModel):
    date: dt_date | None = None
    kind: str | None = None
    start_time: time | None = None
    end_time: time | None = None
    note: str | None = Field(default=None, max_length=2000)
    model_config = ConfigDict(extra="forbid")


class AvailabilityOverrideOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    date: dt_date
    kind: str
    start_time: time | None
    end_time: time | None
    note: str | None
    created_by: int | None
    created_at: datetime


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_type: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _rule_snapshot(r: AvailabilityRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "employee_id": r.employee_id,
        "weekday": r.weekday,
        "kind": r.kind.value,
        "start_time": r.start_time.isoformat() if r.start_time else None,
        "end_time": r.end_time.isoformat() if r.end_time else None,
    }


def _override_snapshot(o: AvailabilityOverride) -> dict[str, Any]:
    return {
        "id": o.id,
        "employee_id": o.employee_id,
        "date": o.date.isoformat(),
        "kind": o.kind.value,
        "start_time": o.start_time.isoformat() if o.start_time else None,
        "end_time": o.end_time.isoformat() if o.end_time else None,
        "note": o.note,
        "created_by": o.created_by,
    }


def _rule_integrity(err: IntegrityError) -> ProblemError:
    msg = str(getattr(err, "orig", err)).lower()
    if "uq_availability_rules_window" in msg:
        return ProblemError(
            status=409,
            code="conflict",
            detail="Availability rule already exists.",
            errors=[{"code": "conflict"}],
        )
    if "ck_availability_rules_time_pair" in msg or "ck_availability_rules_time_order" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid time window.",
            errors=[{"field": "start_time", "code": "invalid_time_window"}],
        )
    if "ck_availability_rules_weekday" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid weekday.",
            errors=[{"field": "weekday", "code": "invalid_weekday"}],
        )
    if "fk_availability_rules_employee_id" in msg:
        return ProblemError(status=404, code="not_found", detail="Employee not found.")
    return ProblemError(
        status=409, code="conflict", detail="Availability rule constraint violation."
    )


def _override_integrity(err: IntegrityError) -> ProblemError:
    msg = str(getattr(err, "orig", err)).lower()
    if "uq_availability_overrides_employee_date_kind" in msg:
        return ProblemError(
            status=409,
            code="conflict",
            detail="Availability override already exists for this date and kind.",
            errors=[{"field": "date", "code": "conflict"}],
        )
    if (
        "ck_availability_overrides_time_pair" in msg
        or "ck_availability_overrides_time_order" in msg
    ):
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid time window.",
            errors=[{"field": "start_time", "code": "invalid_time_window"}],
        )
    if "fk_availability_overrides_employee_id" in msg:
        return ProblemError(status=404, code="not_found", detail="Employee not found.")
    return ProblemError(
        status=409, code="conflict", detail="Availability override constraint violation."
    )


def _self_employee_id(ctx: AuthContext) -> int:
    emp_id = ctx.user.employee_id
    if emp_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No linked employee for current user."
        )
    return int(emp_id)


def _get_rule(db: OrmSession, *, employee_id: int, rule_id: int) -> AvailabilityRule:
    row = db.get(AvailabilityRule, rule_id)
    if row is None or row.employee_id != employee_id:
        raise ProblemError(status=404, code="not_found", detail="Availability rule not found.")
    return row


def _get_override(db: OrmSession, *, employee_id: int, override_id: int) -> AvailabilityOverride:
    row = db.get(AvailabilityOverride, override_id)
    if row is None or row.employee_id != employee_id:
        raise ProblemError(status=404, code="not_found", detail="Availability override not found.")
    return row


# ---------- on-behalf (admin/analyst) ----------


@router.get(
    "/employees/{employee_id}/availability-rules",
    operation_id="availability_rules_list",
    summary="List availability rules for employee",
    openapi_extra={"x-permission": "availability.read"},
)
def list_rules(
    employee_id: int,
    _ctx: AuthContext = Depends(require_permission("availability.read")),
    db: OrmSession = Depends(get_db),
) -> list[dict[str, Any]]:
    ensure_employee(db, employee_id)
    rows = list(
        db.scalars(
            select(AvailabilityRule)
            .where(AvailabilityRule.employee_id == employee_id)
            .order_by(
                AvailabilityRule.weekday.asc(),
                AvailabilityRule.kind.asc(),
                AvailabilityRule.start_time.asc().nullsfirst(),
                AvailabilityRule.id.asc(),
            )
        )
    )
    return [AvailabilityRuleOut.model_validate(r).model_dump() for r in rows]


@router.post(
    "/employees/{employee_id}/availability-rules",
    status_code=201,
    operation_id="availability_rules_create",
    summary="Create availability rule for employee",
    openapi_extra={"x-permission": "availability.create"},
    dependencies=[Depends(require_csrf)],
)
def create_rule(
    employee_id: int,
    body: AvailabilityRuleIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.create")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    ensure_employee(db, employee_id)
    kind = validate_rule_kind(body.kind)
    weekday = validate_weekday(body.weekday)
    validate_window(start_time=body.start_time, end_time=body.end_time)
    validate_rule_no_overlap(
        db=db,
        employee_id=employee_id,
        weekday=weekday,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    row = AvailabilityRule(
        employee_id=employee_id,
        weekday=weekday,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _rule_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.create",
        resource_type="availability_rule",
        resource_id=row.id,
        before=None,
        after=_rule_snapshot(row),
    )
    return AvailabilityRuleOut.model_validate(row).model_dump()


@router.patch(
    "/employees/{employee_id}/availability-rules/{rule_id}",
    operation_id="availability_rules_update",
    summary="Update availability rule for employee",
    openapi_extra={"x-permission": "availability.update"},
    dependencies=[Depends(require_csrf)],
)
def update_rule(
    employee_id: int,
    rule_id: int,
    body: AvailabilityRulePatch,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    ensure_employee(db, employee_id)
    row = _get_rule(db, employee_id=employee_id, rule_id=rule_id)
    before = _rule_snapshot(row)
    data = body.model_dump(exclude_unset=True)
    if "weekday" in data and data["weekday"] is not None:
        row.weekday = validate_weekday(data["weekday"])
    if "kind" in data and data["kind"] is not None:
        row.kind = validate_rule_kind(data["kind"])
    # For time fields: if either provided in payload, respect explicit nulls.
    if "start_time" in data or "end_time" in data:
        row.start_time = data.get("start_time", row.start_time)
        row.end_time = data.get("end_time", row.end_time)
    validate_window(start_time=row.start_time, end_time=row.end_time)
    validate_rule_no_overlap(
        db=db,
        employee_id=employee_id,
        weekday=row.weekday,
        kind=row.kind,
        start_time=row.start_time,
        end_time=row.end_time,
        exclude_rule_id=row.id,
    )
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _rule_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.update",
        resource_type="availability_rule",
        resource_id=row.id,
        before=before,
        after=_rule_snapshot(row),
    )
    return AvailabilityRuleOut.model_validate(row).model_dump()


@router.delete(
    "/employees/{employee_id}/availability-rules/{rule_id}",
    status_code=204,
    operation_id="availability_rules_delete",
    summary="Delete availability rule for employee",
    openapi_extra={"x-permission": "availability.delete"},
    dependencies=[Depends(require_csrf)],
)
def delete_rule(
    employee_id: int,
    rule_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.delete")),
    db: OrmSession = Depends(get_db),
) -> None:
    ensure_employee(db, employee_id)
    row = _get_rule(db, employee_id=employee_id, rule_id=rule_id)
    before = _rule_snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.delete",
        resource_type="availability_rule",
        resource_id=rule_id,
        before=before,
        after=None,
    )


@router.get(
    "/employees/{employee_id}/availability-overrides",
    operation_id="availability_overrides_list",
    summary="List availability overrides for employee",
    openapi_extra={"x-permission": "availability.read"},
)
def list_overrides(
    employee_id: int,
    _ctx: AuthContext = Depends(require_permission("availability.read")),
    db: OrmSession = Depends(get_db),
) -> list[dict[str, Any]]:
    ensure_employee(db, employee_id)
    rows = list(
        db.scalars(
            select(AvailabilityOverride)
            .where(AvailabilityOverride.employee_id == employee_id)
            .order_by(
                AvailabilityOverride.date.asc(),
                AvailabilityOverride.kind.asc(),
                AvailabilityOverride.id.asc(),
            )
        )
    )
    return [AvailabilityOverrideOut.model_validate(r).model_dump() for r in rows]


@router.post(
    "/employees/{employee_id}/availability-overrides",
    status_code=201,
    operation_id="availability_overrides_create",
    summary="Create availability override for employee",
    openapi_extra={"x-permission": "availability.create"},
    dependencies=[Depends(require_csrf)],
)
def create_override(
    employee_id: int,
    body: AvailabilityOverrideIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.create")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    ensure_employee(db, employee_id)
    kind = validate_rule_kind(body.kind)
    validate_window(start_time=body.start_time, end_time=body.end_time)
    validate_override_no_overlap(
        db=db,
        employee_id=employee_id,
        override_date=body.date,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    row = AvailabilityOverride(
        employee_id=employee_id,
        date=body.date,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
        note=body.note,
        created_by=ctx.user.id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _override_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.create",
        resource_type="availability_override",
        resource_id=row.id,
        before=None,
        after=_override_snapshot(row),
    )
    return AvailabilityOverrideOut.model_validate(row).model_dump()


@router.patch(
    "/employees/{employee_id}/availability-overrides/{override_id}",
    operation_id="availability_overrides_update",
    summary="Update availability override for employee",
    openapi_extra={"x-permission": "availability.update"},
    dependencies=[Depends(require_csrf)],
)
def update_override(
    employee_id: int,
    override_id: int,
    body: AvailabilityOverridePatch,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    ensure_employee(db, employee_id)
    row = _get_override(db, employee_id=employee_id, override_id=override_id)
    before = _override_snapshot(row)
    data = body.model_dump(exclude_unset=True)
    if "date" in data and data["date"] is not None:
        row.date = data["date"]
    if "kind" in data and data["kind"] is not None:
        row.kind = validate_rule_kind(data["kind"])
    if "start_time" in data or "end_time" in data:
        row.start_time = data.get("start_time", row.start_time)
        row.end_time = data.get("end_time", row.end_time)
    if "note" in data:
        row.note = data["note"]
    validate_window(start_time=row.start_time, end_time=row.end_time)
    validate_override_no_overlap(
        db=db,
        employee_id=employee_id,
        override_date=row.date,
        kind=row.kind,
        start_time=row.start_time,
        end_time=row.end_time,
        exclude_override_id=row.id,
    )
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _override_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.update",
        resource_type="availability_override",
        resource_id=row.id,
        before=before,
        after=_override_snapshot(row),
    )
    return AvailabilityOverrideOut.model_validate(row).model_dump()


@router.delete(
    "/employees/{employee_id}/availability-overrides/{override_id}",
    status_code=204,
    operation_id="availability_overrides_delete",
    summary="Delete availability override for employee",
    openapi_extra={"x-permission": "availability.delete"},
    dependencies=[Depends(require_csrf)],
)
def delete_override(
    employee_id: int,
    override_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.delete")),
    db: OrmSession = Depends(get_db),
) -> None:
    ensure_employee(db, employee_id)
    row = _get_override(db, employee_id=employee_id, override_id=override_id)
    before = _override_snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.delete",
        resource_type="availability_override",
        resource_id=override_id,
        before=before,
        after=None,
    )


# ---------- self (/me) ----------


@router.get(
    "/me/availability/rules",
    operation_id="me_availability_rules_list",
    summary="List my availability rules",
    openapi_extra={"x-permission": "availability.read_self"},
)
def list_my_rules(
    ctx: AuthContext = Depends(require_permission("availability.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[dict[str, Any]]:
    employee_id = _self_employee_id(ctx)
    rows = list(
        db.scalars(
            select(AvailabilityRule)
            .where(AvailabilityRule.employee_id == employee_id)
            .order_by(
                AvailabilityRule.weekday.asc(),
                AvailabilityRule.kind.asc(),
                AvailabilityRule.start_time.asc().nullsfirst(),
                AvailabilityRule.id.asc(),
            )
        )
    )
    return [AvailabilityRuleOut.model_validate(r).model_dump() for r in rows]


@router.post(
    "/me/availability/rules",
    status_code=201,
    operation_id="me_availability_rules_create",
    summary="Create my availability rule",
    openapi_extra={"x-permission": "availability.create_self"},
    dependencies=[Depends(require_csrf)],
)
def create_my_rule(
    body: AvailabilityRuleIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.create_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    kind = validate_rule_kind(body.kind)
    weekday = validate_weekday(body.weekday)
    validate_window(start_time=body.start_time, end_time=body.end_time)
    validate_rule_no_overlap(
        db=db,
        employee_id=employee_id,
        weekday=weekday,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    row = AvailabilityRule(
        employee_id=employee_id,
        weekday=weekday,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _rule_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.create",
        resource_type="availability_rule",
        resource_id=row.id,
        before=None,
        after=_rule_snapshot(row),
    )
    return AvailabilityRuleOut.model_validate(row).model_dump()


@router.patch(
    "/me/availability/rules/{rule_id}",
    operation_id="me_availability_rules_update",
    summary="Update my availability rule",
    openapi_extra={"x-permission": "availability.update_self"},
    dependencies=[Depends(require_csrf)],
)
def update_my_rule(
    rule_id: int,
    body: AvailabilityRulePatch,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.update_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    row = _get_rule(db, employee_id=employee_id, rule_id=rule_id)
    before = _rule_snapshot(row)
    data = body.model_dump(exclude_unset=True)
    if "weekday" in data and data["weekday"] is not None:
        row.weekday = validate_weekday(data["weekday"])
    if "kind" in data and data["kind"] is not None:
        row.kind = validate_rule_kind(data["kind"])
    if "start_time" in data or "end_time" in data:
        row.start_time = data.get("start_time", row.start_time)
        row.end_time = data.get("end_time", row.end_time)
    validate_window(start_time=row.start_time, end_time=row.end_time)
    validate_rule_no_overlap(
        db=db,
        employee_id=employee_id,
        weekday=row.weekday,
        kind=row.kind,
        start_time=row.start_time,
        end_time=row.end_time,
        exclude_rule_id=row.id,
    )
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _rule_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.update",
        resource_type="availability_rule",
        resource_id=row.id,
        before=before,
        after=_rule_snapshot(row),
    )
    return AvailabilityRuleOut.model_validate(row).model_dump()


@router.delete(
    "/me/availability/rules/{rule_id}",
    status_code=204,
    operation_id="me_availability_rules_delete",
    summary="Delete my availability rule",
    openapi_extra={"x-permission": "availability.delete_self"},
    dependencies=[Depends(require_csrf)],
)
def delete_my_rule(
    rule_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.delete_self")),
    db: OrmSession = Depends(get_db),
) -> None:
    employee_id = _self_employee_id(ctx)
    row = _get_rule(db, employee_id=employee_id, rule_id=rule_id)
    before = _rule_snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.rule.delete",
        resource_type="availability_rule",
        resource_id=rule_id,
        before=before,
        after=None,
    )


@router.get(
    "/me/availability/overrides",
    operation_id="me_availability_overrides_list",
    summary="List my availability overrides",
    openapi_extra={"x-permission": "availability.read_self"},
)
def list_my_overrides(
    ctx: AuthContext = Depends(require_permission("availability.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[dict[str, Any]]:
    employee_id = _self_employee_id(ctx)
    rows = list(
        db.scalars(
            select(AvailabilityOverride)
            .where(AvailabilityOverride.employee_id == employee_id)
            .order_by(
                AvailabilityOverride.date.asc(),
                AvailabilityOverride.kind.asc(),
                AvailabilityOverride.id.asc(),
            )
        )
    )
    return [AvailabilityOverrideOut.model_validate(r).model_dump() for r in rows]


def _b16_availability_impact(
    db: OrmSession,
    *,
    employee_id: int,
    dates: list[dt_date],
    ctx: AuthContext,
    request: Request,
    source_type: str,
    source_id: int | None,
) -> list[Any]:
    from libreschedule.models.schedule import ChangeRequestKind
    from libreschedule.services.schedule import create_change_requests_for_published_impacts

    crs = create_change_requests_for_published_impacts(
        db,
        employee_id=employee_id,
        dates=dates,
        kind=ChangeRequestKind.AVAILABILITY_CHANGE,
        source_type=source_type,
        source_id=source_id,
        requested_by_user_id=ctx.user.id,
    )
    for cr in crs:
        write_audit(
            db,
            action="schedule_change_request.create",
            resource_type="schedule_change_request",
            resource_id=cr.id,
            before=None,
            after={
                "id": cr.id,
                "schedule_id": cr.schedule_id,
                "employee_id": cr.employee_id,
                "kind": cr.kind.value,
                "status": cr.status.value,
                "source_type": cr.source_type,
                "source_id": cr.source_id,
            },
            actor_user_id=ctx.user.id,
            actor_role=ctx.user.role_code,
            ip=client_ip(request),
            user_agent=client_user_agent(request),
            request_id=request_id(request),
        )
    return crs


@router.post(
    "/me/availability/overrides",
    status_code=201,
    operation_id="me_availability_overrides_create",
    summary="Create my availability override",
    openapi_extra={"x-permission": "availability.create_self"},
    dependencies=[Depends(require_csrf)],
)
def create_my_override(
    body: AvailabilityOverrideIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.create_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    kind = validate_rule_kind(body.kind)
    validate_window(start_time=body.start_time, end_time=body.end_time)
    validate_override_no_overlap(
        db=db,
        employee_id=employee_id,
        override_date=body.date,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
    )
    row = AvailabilityOverride(
        employee_id=employee_id,
        date=body.date,
        kind=kind,
        start_time=body.start_time,
        end_time=body.end_time,
        note=body.note,
        created_by=ctx.user.id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _override_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.create",
        resource_type="availability_override",
        resource_id=row.id,
        before=None,
        after=_override_snapshot(row),
    )
    crs = _b16_availability_impact(
        db,
        employee_id=employee_id,
        dates=[row.date],
        ctx=ctx,
        request=request,
        source_type="availability_override",
        source_id=row.id,
    )
    out = AvailabilityOverrideOut.model_validate(row).model_dump()
    if crs:
        out["change_request_id"] = crs[0].id
        out["change_request_ids"] = [c.id for c in crs]
        out["message"] = "Availability saved; published shift impact requires Analyst review."
    return out


@router.patch(
    "/me/availability/overrides/{override_id}",
    operation_id="me_availability_overrides_update",
    summary="Update my availability override",
    openapi_extra={"x-permission": "availability.update_self"},
    dependencies=[Depends(require_csrf)],
)
def update_my_override(
    override_id: int,
    body: AvailabilityOverridePatch,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.update_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    row = _get_override(db, employee_id=employee_id, override_id=override_id)
    before = _override_snapshot(row)
    data = body.model_dump(exclude_unset=True)
    if "date" in data and data["date"] is not None:
        row.date = data["date"]
    if "kind" in data and data["kind"] is not None:
        row.kind = validate_rule_kind(data["kind"])
    if "start_time" in data or "end_time" in data:
        row.start_time = data.get("start_time", row.start_time)
        row.end_time = data.get("end_time", row.end_time)
    if "note" in data:
        row.note = data["note"]
    validate_window(start_time=row.start_time, end_time=row.end_time)
    validate_override_no_overlap(
        db=db,
        employee_id=employee_id,
        override_date=row.date,
        kind=row.kind,
        start_time=row.start_time,
        end_time=row.end_time,
        exclude_override_id=row.id,
    )
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _override_integrity(err) from err
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.update",
        resource_type="availability_override",
        resource_id=row.id,
        before=before,
        after=_override_snapshot(row),
    )
    return AvailabilityOverrideOut.model_validate(row).model_dump()


@router.delete(
    "/me/availability/overrides/{override_id}",
    status_code=204,
    operation_id="me_availability_overrides_delete",
    summary="Delete my availability override",
    openapi_extra={"x-permission": "availability.delete_self"},
    dependencies=[Depends(require_csrf)],
)
def delete_my_override(
    override_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("availability.delete_self")),
    db: OrmSession = Depends(get_db),
) -> None:
    employee_id = _self_employee_id(ctx)
    row = _get_override(db, employee_id=employee_id, override_id=override_id)
    before = _override_snapshot(row)
    db.delete(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="availability.override.delete",
        resource_type="availability_override",
        resource_id=override_id,
        before=before,
        after=None,
    )
