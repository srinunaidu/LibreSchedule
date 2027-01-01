# SPDX-License-Identifier: Apache-2.0
"""Time-off types and requests endpoints (B09)."""

from __future__ import annotations

import base64
from datetime import date as dt_date
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select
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
from libreschedule.models.time_off import PartialDay, TimeOffRequest, TimeOffStatus, TimeOffType
from libreschedule.models.workforce import Employee
from libreschedule.services.time_off import (
    approve_request,
    cancel_request,
    decline_request,
    ensure_employee,
    ensure_time_off_type,
    notify_time_off_decision,
    request_snapshot,
    utcnow,
    validate_dates,
)

router = APIRouter(tags=["time-off"])


# ---------- Schemas ----------


class TimeOffTypeIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    counts_as_absence: bool = True


class TimeOffTypePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    counts_as_absence: bool | None = None
    archived: bool | None = None


class TimeOffTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    counts_as_absence: bool
    archived_at: datetime | None


class TimeOffRequestIn(BaseModel):
    type_id: int
    start_date: dt_date
    end_date: dt_date
    partial_day: str = "full"
    reason: str | None = Field(default=None, max_length=2000)


class DecisionIn(BaseModel):
    decision_note: str | None = Field(default=None, max_length=2000)


class TimeOffRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    type_id: int
    start_date: dt_date
    end_date: dt_date
    partial_day: str
    reason: str | None
    status: str
    submitted_at: datetime
    decided_by: int | None
    decided_at: datetime | None
    decision_note: str | None
    created_at: datetime
    updated_at: datetime


class TimeOffRequestListOut(BaseModel):
    items: list[TimeOffRequestOut]
    page: int
    page_size: int
    total: int


class CursorPageOut(BaseModel):
    items: list[TimeOffRequestOut]
    next_cursor: str | None


# ---------- Helpers ----------


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="time_off_request",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _parse_partial_day(value: str) -> PartialDay:
    try:
        return PartialDay(value)
    except ValueError:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid partial_day.",
            errors=[{"field": "partial_day", "code": "invalid_partial_day"}],
        ) from None


def _parse_status_filter(value: str | None) -> TimeOffStatus | None:
    if value is None:
        return None
    try:
        return TimeOffStatus(value)
    except ValueError:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid status filter.",
            errors=[{"field": "status", "code": "invalid_status"}],
        ) from None


def _type_out(row: TimeOffType) -> dict[str, Any]:
    return TimeOffTypeOut.model_validate(row).model_dump()


def _req_out(row: TimeOffRequest) -> dict[str, Any]:
    # Ensure enum values serialized as strings.
    return {
        "id": row.id,
        "employee_id": row.employee_id,
        "type_id": row.type_id,
        "start_date": row.start_date,
        "end_date": row.end_date,
        "partial_day": row.partial_day.value,
        "reason": row.reason,
        "status": row.status.value,
        "submitted_at": row.submitted_at,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at,
        "decision_note": row.decision_note,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _encode_cursor(req_id: int) -> str:
    return base64.urlsafe_b64encode(str(req_id).encode()).decode()


def _decode_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        val = int(raw)
        if val <= 0:
            raise ValueError
        return val
    except Exception as err:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid cursor.",
            errors=[{"field": "cursor", "code": "invalid_cursor"}],
        ) from err


def _self_employee_id(ctx: AuthContext) -> int:
    emp_id = ctx.user.employee_id
    if emp_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No linked employee for current user."
        )
    return int(emp_id)


def _get_request(db: OrmSession, request_id_value: int) -> TimeOffRequest:
    row = db.get(TimeOffRequest, request_id_value)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Time-off request not found.")
    return row


def _get_request_for_employee(
    db: OrmSession, *, request_id_value: int, employee_id: int
) -> TimeOffRequest:
    row = db.get(TimeOffRequest, request_id_value)
    if row is None or row.employee_id != employee_id:
        # No existence leak.
        raise ProblemError(status=404, code="not_found", detail="Time-off request not found.")
    return row


# ---------- Time-off types ----------


@router.get(
    "/time-off-types",
    operation_id="time_off_types_list",
    summary="List time-off types",
    openapi_extra={"x-permission": "time_off_types.read"},
)
def list_time_off_types(
    include_archived: bool = False,
    _ctx: AuthContext = Depends(require_permission("time_off_types.read")),
    db: OrmSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(TimeOffType).order_by(TimeOffType.code.asc(), TimeOffType.id.asc())
    if not include_archived:
        stmt = stmt.where(TimeOffType.archived_at.is_(None))
    return [_type_out(r) for r in db.scalars(stmt)]


@router.post(
    "/time-off-types",
    status_code=201,
    operation_id="time_off_types_create",
    summary="Create time-off type",
    openapi_extra={"x-permission": "time_off_types.create"},
    dependencies=[Depends(require_csrf)],
)
def create_time_off_type(
    body: TimeOffTypeIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off_types.create")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = TimeOffType(
        code=body.code.strip(),
        name=body.name.strip(),
        counts_as_absence=body.counts_as_absence,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Time-off type code already exists.",
            errors=[{"field": "code", "code": "conflict"}],
        ) from err
    write_audit(
        db,
        action="org.time_off_type.create",
        resource_type="time_off_type",
        resource_id=row.id,
        before=None,
        after={
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "counts_as_absence": row.counts_as_absence,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    return _type_out(row)


@router.get(
    "/time-off-types/{type_id}",
    operation_id="time_off_types_get",
    summary="Get time-off type",
    openapi_extra={"x-permission": "time_off_types.read"},
)
def get_time_off_type(
    type_id: int,
    _ctx: AuthContext = Depends(require_permission("time_off_types.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = db.get(TimeOffType, type_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Time-off type not found.")
    return _type_out(row)


@router.patch(
    "/time-off-types/{type_id}",
    operation_id="time_off_types_update",
    summary="Update time-off type",
    openapi_extra={"x-permission": "time_off_types.update"},
    dependencies=[Depends(require_csrf)],
)
def update_time_off_type(
    type_id: int,
    body: TimeOffTypePatch,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off_types.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = db.get(TimeOffType, type_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Time-off type not found.")
    before = {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "counts_as_absence": row.counts_as_absence,
        "archived_at": row.archived_at.isoformat() if row.archived_at else None,
    }
    if body.code is not None:
        row.code = body.code.strip()
    if body.name is not None:
        row.name = body.name.strip()
    if body.counts_as_absence is not None:
        row.counts_as_absence = body.counts_as_absence
    if body.archived is not None:
        row.archived_at = utcnow() if body.archived else None
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Time-off type code already exists.",
            errors=[{"field": "code", "code": "conflict"}],
        ) from err
    write_audit(
        db,
        action="org.time_off_type.update",
        resource_type="time_off_type",
        resource_id=row.id,
        before=before,
        after={
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "counts_as_absence": row.counts_as_absence,
            "archived_at": row.archived_at.isoformat() if row.archived_at else None,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    return _type_out(row)


# ---------- Admin/Analyst requests queue ----------


@router.get(
    "/time-off-requests",
    operation_id="time_off_requests_list",
    summary="List time-off requests (review queue)",
    openapi_extra={"x-permission": "time_off.read"},
)
def list_time_off_requests(
    status: str | None = None,
    employee_id: int | None = None,
    site_id: int | None = None,
    team_id: int | None = None,
    from_date: dt_date | None = Query(default=None, alias="from"),
    to_date: dt_date | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _ctx: AuthContext = Depends(require_permission("time_off.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    status_filter = _parse_status_filter(status)
    stmt = select(TimeOffRequest)
    count_stmt = select(func.count()).select_from(TimeOffRequest)

    filters = []
    if status_filter is not None:
        filters.append(TimeOffRequest.status == status_filter)
    if employee_id is not None:
        filters.append(TimeOffRequest.employee_id == employee_id)
    if from_date is not None:
        filters.append(TimeOffRequest.end_date >= from_date)
    if to_date is not None:
        filters.append(TimeOffRequest.start_date <= to_date)
    if site_id is not None or team_id is not None:
        stmt = stmt.join(Employee, Employee.id == TimeOffRequest.employee_id)
        count_stmt = count_stmt.join(Employee, Employee.id == TimeOffRequest.employee_id)
        if site_id is not None:
            filters.append(Employee.site_id == site_id)
        if team_id is not None:
            filters.append(Employee.team_id == team_id)

    if filters:
        stmt = stmt.where(and_(*filters))
        count_stmt = count_stmt.where(and_(*filters))

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(TimeOffRequest.submitted_at.desc(), TimeOffRequest.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_req_out(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get(
    "/time-off-requests/{request_id_value}",
    operation_id="time_off_requests_get",
    summary="Get time-off request",
    openapi_extra={"x-permission": "time_off.read"},
)
def get_time_off_request(
    request_id_value: int,
    _ctx: AuthContext = Depends(require_permission("time_off.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    return _req_out(_get_request(db, request_id_value))


@router.post(
    "/time-off-requests/{request_id_value}/approve",
    operation_id="time_off_requests_approve",
    summary="Approve time-off request",
    openapi_extra={"x-permission": "time_off.approve"},
    dependencies=[Depends(require_csrf)],
)
def approve_time_off_request(
    request_id_value: int,
    body: DecisionIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off.approve")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = _get_request(db, request_id_value)
    before = request_snapshot(row)
    row = approve_request(db, req=row, actor_user_id=ctx.user.id, decision_note=body.decision_note)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="time_off.approve",
        resource_id=row.id,
        before=before,
        after=request_snapshot(row),
    )
    notify_time_off_decision(db, req=row, outcome="approved", decision_note=body.decision_note)
    return _req_out(row)


@router.post(
    "/time-off-requests/{request_id_value}/decline",
    operation_id="time_off_requests_decline",
    summary="Decline time-off request",
    openapi_extra={"x-permission": "time_off.decline"},
    dependencies=[Depends(require_csrf)],
)
def decline_time_off_request(
    request_id_value: int,
    body: DecisionIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off.decline")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = _get_request(db, request_id_value)
    before = request_snapshot(row)
    row = decline_request(db, req=row, actor_user_id=ctx.user.id, decision_note=body.decision_note)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="time_off.decline",
        resource_id=row.id,
        before=before,
        after=request_snapshot(row),
    )
    notify_time_off_decision(db, req=row, outcome="declined", decision_note=body.decision_note)
    return _req_out(row)


@router.post(
    "/time-off-requests/{request_id_value}/cancel",
    operation_id="time_off_requests_cancel",
    summary="Cancel time-off request (admin, approved-only path)",
    openapi_extra={"x-permission": "time_off.cancel"},
    dependencies=[Depends(require_csrf)],
)
def admin_cancel_time_off_request(
    request_id_value: int,
    body: DecisionIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off.cancel")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    row = _get_request(db, request_id_value)
    # Contract: admin cancel endpoint is the approved-only path.
    if row.status != TimeOffStatus.APPROVED:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Admin cancel endpoint is only for approved time-off requests.",
            errors=[{"code": "invalid_transition", "from": row.status.value, "to": "cancelled"}],
        )
    before = request_snapshot(row)
    row = cancel_request(
        db,
        req=row,
        actor_user_id=ctx.user.id,
        decision_note=body.decision_note,
        is_admin=True,
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="time_off.cancel",
        resource_id=row.id,
        before=before,
        after=request_snapshot(row),
    )
    notify_time_off_decision(db, req=row, outcome="cancelled", decision_note=body.decision_note)
    return _req_out(row)


# ---------- ESS self-service ----------


@router.get(
    "/me/time-off",
    operation_id="me_time_off_list",
    summary="List my time-off requests",
    openapi_extra={"x-permission": "time_off.read_self"},
)
def list_my_time_off(
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    status: str | None = None,
    ctx: AuthContext = Depends(require_permission("time_off.read_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    status_filter = _parse_status_filter(status)
    stmt = select(TimeOffRequest).where(TimeOffRequest.employee_id == employee_id)
    if status_filter is not None:
        stmt = stmt.where(TimeOffRequest.status == status_filter)
    if cursor is not None:
        cursor_id = _decode_cursor(cursor)
        stmt = stmt.where(TimeOffRequest.id < cursor_id)
    rows = list(db.scalars(stmt.order_by(TimeOffRequest.id.desc()).limit(limit + 1)))
    next_cursor: str | None = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _encode_cursor(rows[-1].id)
    return {"items": [_req_out(r) for r in rows], "next_cursor": next_cursor}


@router.post(
    "/me/time-off",
    status_code=201,
    operation_id="me_time_off_create",
    summary="Submit my time-off request",
    openapi_extra={"x-permission": "time_off.create_self"},
    dependencies=[Depends(require_csrf)],
)
def create_my_time_off(
    body: TimeOffRequestIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off.create_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    ensure_employee(db, employee_id)
    type_row = ensure_time_off_type(db, body.type_id)
    partial_day = _parse_partial_day(body.partial_day)
    validate_dates(start_date=body.start_date, end_date=body.end_date, partial_day=partial_day)

    row = TimeOffRequest(
        employee_id=employee_id,
        type_id=type_row.id,
        start_date=body.start_date,
        end_date=body.end_date,
        partial_day=partial_day,
        reason=body.reason,
        status=TimeOffStatus.SUBMITTED,
        submitted_at=utcnow(),
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="time_off.submit",
        resource_id=row.id,
        before=None,
        after=request_snapshot(row),
    )
    # B16/Q6: if request touches published assignments, create change request(s).
    from datetime import timedelta

    from libreschedule.models.schedule import ChangeRequestKind
    from libreschedule.services.schedule import create_change_requests_for_published_impacts

    dates = [
        body.start_date + timedelta(days=i)
        for i in range((body.end_date - body.start_date).days + 1)
    ]
    crs = create_change_requests_for_published_impacts(
        db,
        employee_id=employee_id,
        dates=dates,
        kind=ChangeRequestKind.TIME_OFF_TOUCH,
        source_type="time_off_request",
        source_id=row.id,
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
    out = _req_out(row)
    if crs:
        out["change_request_id"] = crs[0].id
        out["change_request_ids"] = [c.id for c in crs]
        out["message"] = "Time-off submitted; published shift impact requires Analyst review."
    return out


@router.post(
    "/me/time-off/{request_id_value}/cancel",
    operation_id="me_time_off_cancel",
    summary="Cancel my submitted time-off request",
    openapi_extra={"x-permission": "time_off.cancel_self"},
    dependencies=[Depends(require_csrf)],
)
def cancel_my_time_off(
    request_id_value: int,
    body: DecisionIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("time_off.cancel_self")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    employee_id = _self_employee_id(ctx)
    row = _get_request_for_employee(db, request_id_value=request_id_value, employee_id=employee_id)
    # ESS can cancel only own submitted request.
    if row.status != TimeOffStatus.SUBMITTED:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Only a submitted time-off request can be cancelled by the employee.",
            errors=[{"code": "invalid_transition", "from": row.status.value, "to": "cancelled"}],
        )
    before = request_snapshot(row)
    row = cancel_request(
        db,
        req=row,
        actor_user_id=ctx.user.id,
        decision_note=body.decision_note,
        is_admin=False,
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="time_off.cancel",
        resource_id=row.id,
        before=before,
        after=request_snapshot(row),
    )
    # Contract requires notification row on cancel decision (best-effort to linked user).
    notify_time_off_decision(db, req=row, outcome="cancelled", decision_note=body.decision_note)
    return _req_out(row)
