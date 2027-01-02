# SPDX-License-Identifier: Apache-2.0
"""Unified approvals inbox + open-shifts management endpoints (B23)."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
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
from libreschedule.models.auth import User
from libreschedule.models.org import ShiftTemplate
from libreschedule.models.schedule import (
    ChangeRequestKind,
    ChangeRequestStatus,
    Schedule,
    ScheduleAssignment,
    ScheduleChangeRequest,
    ScheduleStatus,
)
from libreschedule.models.swap import SwapKind, SwapRequest, SwapStatus
from libreschedule.models.time_off import TimeOffRequest, TimeOffStatus
from libreschedule.models.workforce import Employee
from libreschedule.services import manager_scope, scheduling_rules
from libreschedule.services.notifications import notify
from libreschedule.services.schedule import (
    decide_change_request,
    delete_assignment,
    ensure_not_past_date,
    get_schedule_or_404,
    new_version_from_published,
    update_assignment,
)
from libreschedule.services.swaps import approve_swap_request, decline_swap_request
from libreschedule.services.time_off import (
    approve_request as approve_time_off,
)
from libreschedule.services.time_off import (
    decline_request as decline_time_off,
)
from libreschedule.services.time_off import notify_time_off_decision
from libreschedule.services.time_off import request_snapshot as time_off_snapshot

logger = logging.getLogger(__name__)

router = APIRouter(tags=["approvals"])
open_shifts_router = APIRouter(tags=["open-shifts"])


# ---- Schemas ----


class InboxItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_type: Literal["time_off", "swap", "giveaway", "open_shift_claim", "availability_change"]
    id: int
    status: str
    site_id: int | None = None
    team_id: int | None = None
    employee_id: int | None = None
    requester_name: str | None = None
    submitted_at: datetime | None = None
    date_start: date | None = None
    date_end: date | None = None
    summary: str
    constraint_check: dict[str, Any] | None = None
    refs: dict[str, Any] = Field(default_factory=dict)


class InboxListOut(BaseModel):
    items: list[InboxItemOut]
    total: int
    limit: int
    offset: int


class DecisionIn(BaseModel):
    decision_note: str | None = Field(default=None, max_length=2000)


class DecisionOut(BaseModel):
    item_type: str
    id: int
    status: str
    detail: str = "ok"
    # Optional domain payloads for UI convenience
    draft_schedule_id: int | None = None


class BulkTimeOffIn(BaseModel):
    action: Literal["approve", "decline"]
    ids: list[int] = Field(min_length=1)
    decision_note: str | None = Field(default=None, max_length=2000)


class BulkTimeOffResultItem(BaseModel):
    id: int
    status: str | None = None
    ok: bool
    code: str | None = None
    detail: str | None = None


class BulkTimeOffOut(BaseModel):
    action: str
    total: int
    succeeded: int
    failed: int
    items: list[BulkTimeOffResultItem]


# ---- helpers ----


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


def _employee_name(emp: Employee | None) -> str | None:
    if emp is None:
        return None
    # minimal display name, no PII beyond display name
    name = " ".join(p for p in [emp.first_name, emp.last_name] if p)
    return name or f"Employee #{emp.id}"


def _time_off_item(row: TimeOffRequest) -> InboxItemOut:
    emp = row.employee
    return InboxItemOut(
        item_type="time_off",
        id=row.id,
        status=row.status.value,
        site_id=getattr(emp, "site_id", None),
        team_id=getattr(emp, "team_id", None),
        employee_id=row.employee_id,
        requester_name=_employee_name(emp),
        submitted_at=row.submitted_at,
        date_start=row.start_date,
        date_end=row.end_date,
        summary=f"Time off {row.start_date.isoformat()}–{row.end_date.isoformat()}",
        refs={"request_id": row.id, "type_id": row.type_id},
    )


def _swap_item_type(row: SwapRequest) -> Literal["swap", "giveaway", "open_shift_claim"]:
    if row.kind == SwapKind.SWAP:
        return "swap"
    # giveaway: distinguish open-shift claim (claimant claimed an open assignment)
    req_asg = row.requester_assignment
    if req_asg is not None and req_asg.employee_id is None:
        return "open_shift_claim"
    # fallback heuristic
    if row.requester_employee_id == row.target_employee_id and row.target_assignment_id is None:
        return "open_shift_claim"
    return "giveaway"


def _swap_item(row: SwapRequest) -> InboxItemOut:
    emp = row.requester_employee
    asg = row.requester_assignment
    sched = row.schedule
    item_type = _swap_item_type(row)
    date_val = asg.date if asg else None
    return InboxItemOut(
        item_type=item_type,
        id=row.id,
        status=row.status.value,
        site_id=sched.site_id if sched else getattr(emp, "site_id", None),
        team_id=getattr(emp, "team_id", None),
        employee_id=row.requester_employee_id,
        requester_name=_employee_name(emp),
        submitted_at=row.created_at,
        date_start=date_val,
        date_end=date_val,
        summary=(
            f"{item_type.replace('_', ' ').title()} for "
            f"{date_val.isoformat() if date_val else 'shift'}"
        ),
        constraint_check=None,
        refs={
            "schedule_id": row.schedule_id,
            "requester_assignment_id": row.requester_assignment_id,
            "target_employee_id": row.target_employee_id,
            "kind": row.kind.value,
        },
    )


def _change_request_item(row: ScheduleChangeRequest) -> InboxItemOut:
    emp = row.employee
    kind_label = (
        "Availability change"
        if row.kind == ChangeRequestKind.AVAILABILITY_CHANGE
        else "Time-off change"
    )
    return InboxItemOut(
        item_type="availability_change",
        id=row.id,
        status=row.status.value,
        site_id=row.site_id,
        team_id=getattr(emp, "team_id", None),
        employee_id=row.employee_id,
        requester_name=_employee_name(emp),
        submitted_at=row.created_at,
        date_start=row.week_start,
        date_end=row.week_start,
        summary=f"{kind_label} (week {row.week_start.isoformat() if row.week_start else 'n/a'})",
        constraint_check=None,
        refs={
            "schedule_id": row.schedule_id,
            "source_type": row.source_type,
            "source_id": row.source_id,
            "kind": row.kind.value,
        },
    )


def _parse_date(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as err:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Invalid {field}.",
            errors=[{"field": field, "code": "invalid_date"}],
        ) from err


def _matches_date_window(
    *,
    item_start: date | None,
    item_end: date | None,
    from_date: date | None,
    to_date: date | None,
) -> bool:
    if from_date is None and to_date is None:
        return True
    # If item has no dates, include only when no filter is applied (handled above).
    if item_start is None and item_end is None:
        return False
    s = item_start or item_end
    e = item_end or item_start
    if s is None or e is None:
        return False
    if from_date is not None and e < from_date:
        return False
    return not (to_date is not None and s > to_date)


def _list_time_off_items(
    db: OrmSession,
    *,
    status: str | None,
    site_id: int | None,
    team_id: int | None,
    from_date: date | None,
    to_date: date | None,
) -> list[InboxItemOut]:
    stmt = select(TimeOffRequest).join(Employee, Employee.id == TimeOffRequest.employee_id)
    if status:
        try:
            stmt = stmt.where(TimeOffRequest.status == TimeOffStatus(status))
        except ValueError as err:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid status for time_off.",
                errors=[{"field": "status", "code": "invalid_status"}],
            ) from err
    else:
        stmt = stmt.where(TimeOffRequest.status == TimeOffStatus.SUBMITTED)
    if site_id is not None:
        stmt = stmt.where(Employee.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    if from_date is not None:
        stmt = stmt.where(TimeOffRequest.end_date >= from_date)
    if to_date is not None:
        stmt = stmt.where(TimeOffRequest.start_date <= to_date)
    rows = list(
        db.scalars(stmt.order_by(TimeOffRequest.submitted_at.desc(), TimeOffRequest.id.desc()))
    )
    return [_time_off_item(r) for r in rows]


def _list_swap_items(
    db: OrmSession,
    *,
    status: str | None,
    site_id: int | None,
    team_id: int | None,
    from_date: date | None,
    to_date: date | None,
    kind_filter: Literal["swap", "giveaway", "open_shift_claim"] | None,
) -> list[InboxItemOut]:
    stmt = (
        select(SwapRequest)
        .join(Employee, Employee.id == SwapRequest.requester_employee_id)
        .join(Schedule, Schedule.id == SwapRequest.schedule_id)
        .join(ScheduleAssignment, ScheduleAssignment.id == SwapRequest.requester_assignment_id)
    )
    if status:
        try:
            stmt = stmt.where(SwapRequest.status == SwapStatus(status))
        except ValueError as err:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid status for swap.",
                errors=[{"field": "status", "code": "invalid_status"}],
            ) from err
    else:
        stmt = stmt.where(SwapRequest.status == SwapStatus.PENDING_APPROVAL)
    if site_id is not None:
        stmt = stmt.where(Schedule.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    if from_date is not None:
        stmt = stmt.where(ScheduleAssignment.date >= from_date)
    if to_date is not None:
        stmt = stmt.where(ScheduleAssignment.date <= to_date)
    if kind_filter == "swap":
        stmt = stmt.where(SwapRequest.kind == SwapKind.SWAP)
    elif kind_filter in ("giveaway", "open_shift_claim"):
        stmt = stmt.where(SwapRequest.kind == SwapKind.GIVEAWAY)
    rows = list(db.scalars(stmt.order_by(SwapRequest.created_at.desc(), SwapRequest.id.desc())))
    items = [_swap_item(r) for r in rows]
    if kind_filter in ("giveaway", "open_shift_claim"):
        items = [i for i in items if i.item_type == kind_filter]
    return items


def _list_change_items(
    db: OrmSession,
    *,
    status: str | None,
    site_id: int | None,
    team_id: int | None,
    from_date: date | None,
    to_date: date | None,
) -> list[InboxItemOut]:
    stmt = select(ScheduleChangeRequest).join(
        Employee, Employee.id == ScheduleChangeRequest.employee_id
    )
    if status:
        try:
            stmt = stmt.where(ScheduleChangeRequest.status == ChangeRequestStatus(status))
        except ValueError as err:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid status for availability_change.",
                errors=[{"field": "status", "code": "invalid_status"}],
            ) from err
    else:
        stmt = stmt.where(ScheduleChangeRequest.status == ChangeRequestStatus.PENDING_REVIEW)
    if site_id is not None:
        stmt = stmt.where(ScheduleChangeRequest.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    if from_date is not None:
        stmt = stmt.where(ScheduleChangeRequest.week_start >= from_date)
    if to_date is not None:
        stmt = stmt.where(ScheduleChangeRequest.week_start <= to_date)
    rows = list(
        db.scalars(
            stmt.order_by(ScheduleChangeRequest.created_at.desc(), ScheduleChangeRequest.id.desc())
        )
    )
    return [_change_request_item(r) for r in rows]


@router.get(
    "/approvals/inbox",
    operation_id="approvals_inbox_list",
    summary="List unified approval inbox items",
    openapi_extra={"x-permission": "approvals.read"},
)
def approvals_inbox_list(
    type: str | None = Query(
        default=None, description="time_off|swap|giveaway|open_shift_claim|availability_change"
    ),
    status: str | None = Query(default=None),
    site_id: int | None = None,
    team_id: int | None = None,
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _ctx: AuthContext = Depends(require_permission("approvals.read")),
    db: OrmSession = Depends(get_db),
) -> InboxListOut:
    allowed_types = {"time_off", "swap", "giveaway", "open_shift_claim", "availability_change"}
    if type is not None and type not in allowed_types:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid type filter.",
            errors=[{"field": "type", "code": "invalid_type"}],
        )
    fd = _parse_date(from_date, "from")
    td = _parse_date(to_date, "to")

    items: list[InboxItemOut] = []
    want = {type} if type else allowed_types
    if "time_off" in want:
        items.extend(
            _list_time_off_items(
                db, status=status, site_id=site_id, team_id=team_id, from_date=fd, to_date=td
            )
        )
    for swap_kind in ("swap", "giveaway", "open_shift_claim"):
        if swap_kind in want:
            items.extend(
                _list_swap_items(
                    db,
                    status=status,
                    site_id=site_id,
                    team_id=team_id,
                    from_date=fd,
                    to_date=td,
                    kind_filter=swap_kind,
                )
            )
    if "availability_change" in want:
        items.extend(
            _list_change_items(
                db, status=status, site_id=site_id, team_id=team_id, from_date=fd, to_date=td
            )
        )

    # de-dupe (swap kinds queried separately may overlap if type not specified)
    seen: set[tuple[str, int]] = set()
    deduped: list[InboxItemOut] = []
    for it in items:
        k = (it.item_type, it.id)
        if k in seen:
            continue
        seen.add(k)
        deduped.append(it)

    deduped.sort(key=lambda x: x.submitted_at or datetime.min, reverse=True)
    total = len(deduped)
    page = deduped[offset : offset + limit]
    return InboxListOut(items=page, total=total, limit=limit, offset=offset)


def _require_decision_note_for_decline(decision: str, note: str | None) -> None:
    if decision == "decline" and not note:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="decision_note is required when declining.",
            errors=[{"field": "decision_note", "code": "required", "message": "Reason required"}],
        )


def _decide_time_off(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    row: TimeOffRequest,
    decision: str,
    note: str | None,
) -> DecisionOut:
    target = TimeOffStatus.APPROVED if decision == "approve" else TimeOffStatus.DECLINED
    if row.status == target:
        return DecisionOut(item_type="time_off", id=row.id, status=row.status.value, detail="noop")
    if row.status != TimeOffStatus.SUBMITTED:
        # let service raise canonical invalid_transition
        pass
    before = time_off_snapshot(row)
    if decision == "approve":
        row = approve_time_off(db, req=row, actor_user_id=ctx.user.id, decision_note=note)
        action = "time_off.approve"
        outcome = "approved"
    else:
        row = decline_time_off(db, req=row, actor_user_id=ctx.user.id, decision_note=note)
        action = "time_off.decline"
        outcome = "declined"
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=action,
        resource_type="time_off_request",
        resource_id=row.id,
        before=before,
        after=time_off_snapshot(row),
    )
    try:
        notify_time_off_decision(db, req=row, outcome=outcome, decision_note=note)
    except Exception:
        logger.exception("notification_failed kind=time_off_decision request_id=%s", row.id)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="approval.decide",
        resource_type="time_off_request",
        resource_id=row.id,
        before={"status": before.get("status") if before else None},
        after={"status": row.status.value, "decision": decision},
    )
    return DecisionOut(item_type="time_off", id=row.id, status=row.status.value)


def _decide_swap(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    row: SwapRequest,
    decision: str,
    note: str | None,
) -> DecisionOut:
    item_type = _swap_item_type(row)
    target = SwapStatus.APPROVED if decision == "approve" else SwapStatus.DECLINED
    if row.status == target:
        return DecisionOut(item_type=item_type, id=row.id, status=row.status.value, detail="noop")
    before = {"status": row.status.value}
    draft_id: int | None = None
    if decision == "approve":
        row, draft, _summary = approve_swap_request(
            db, req=row, actor_user_id=ctx.user.id, decision_note=note
        )
        draft_id = draft.id
        action = "swap.approve"
        after: dict[str, Any] = {"status": row.status.value, "draft_schedule_id": draft_id}
    else:
        row = decline_swap_request(db, req=row, actor_user_id=ctx.user.id, decision_note=note)
        action = "swap.decline"
        after = {"status": row.status.value}
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=action,
        resource_type="swap_request",
        resource_id=row.id,
        before=before,
        after=after,
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="approval.decide",
        resource_type="swap_request",
        resource_id=row.id,
        before=before,
        after={"status": row.status.value, "decision": decision},
    )
    outcome = "approved" if decision == "approve" else "declined"
    link = "/me/shift-requests"
    for emp_id in dict.fromkeys([row.requester_employee_id, row.target_employee_id]):
        if emp_id is None:
            continue
        _safe_notify(
            db,
            user_id=_employee_user_id(db, int(emp_id)),
            kind="swap_decision",
            title=f"Shift request {outcome}",
            body=(
                f"Your shift {row.kind.value} request was {outcome}."
                + (f" Note: {note}" if note else "")
            ),
            link=link,
            payload={
                "kind": "swap_decision",
                "item_type": item_type,
                "id": row.id,
                "decision": outcome,
                "reason": note,
            },
            send_email=True,
        )
    return DecisionOut(
        item_type=item_type, id=row.id, status=row.status.value, draft_schedule_id=draft_id
    )


def _decide_change_request(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    row: ScheduleChangeRequest,
    decision: str,
    note: str | None,
) -> DecisionOut:
    approve = decision == "approve"
    target = ChangeRequestStatus.APPROVED if approve else ChangeRequestStatus.REJECTED
    if row.status == target:
        return DecisionOut(
            item_type="availability_change", id=row.id, status=row.status.value, detail="noop"
        )
    before = {"id": row.id, "status": row.status.value}
    row, draft, draft_created = decide_change_request(
        db, req=row, approve=approve, actor_user_id=ctx.user.id, decision_note=note
    )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="schedule_change_request.decide",
        resource_type="schedule_change_request",
        resource_id=row.id,
        before=before,
        after={
            "status": row.status.value,
            "decision": "approved" if approve else "rejected",
            "draft_schedule_id": draft.id if draft else None,
        },
    )
    if draft is not None and draft_created:
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="schedule.new_version",
            resource_type="schedule",
            resource_id=draft.id,
            before={
                "source_schedule_id": row.schedule_id,
                "trigger": "schedule_change_request.approve",
            },
            after={
                "id": draft.id,
                "version": draft.version,
                "supersedes_id": draft.supersedes_id,
                "status": draft.status.value,
            },
        )
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="approval.decide",
        resource_type="schedule_change_request",
        resource_id=row.id,
        before={"status": before["status"]},
        after={"status": row.status.value, "decision": decision},
    )
    outcome = "approved" if approve else "declined"
    _safe_notify(
        db,
        user_id=_employee_user_id(db, row.employee_id),
        kind="availability_change_decision",
        title=f"Availability change {outcome}",
        body=(
            f"Your availability/schedule change request was {outcome}."
            + (f" Note: {note}" if note else "")
        ),
        link="/me/availability",
        payload={
            "kind": "availability_change_decision",
            "item_type": "availability_change",
            "id": row.id,
            "decision": outcome,
            "reason": note,
        },
    )
    return DecisionOut(
        item_type="availability_change",
        id=row.id,
        status=row.status.value,
        draft_schedule_id=draft.id if draft else None,
    )


def _get_swap_for_inbox(db: OrmSession, item_id: int) -> SwapRequest:
    row = db.get(SwapRequest, item_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Swap request not found.")
    return row


def _get_change_for_inbox(db: OrmSession, item_id: int) -> ScheduleChangeRequest:
    row = db.get(ScheduleChangeRequest, item_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Change request not found.")
    return row


def _get_time_off_for_inbox(db: OrmSession, item_id: int) -> TimeOffRequest:
    row = db.get(TimeOffRequest, item_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Time-off request not found.")
    return row


def _employee_user_id(db: OrmSession, employee_id: int) -> int | None:
    row = db.scalar(select(User.id).where(User.employee_id == employee_id, User.active.is_(True)))
    return int(row) if row is not None else None


def _safe_notify(
    db: OrmSession,
    *,
    user_id: int | None,
    kind: str,
    title: str,
    body: str,
    link: str,
    payload: dict[str, Any],
    send_email: bool = False,
) -> None:
    if user_id is None:
        return
    try:
        notify(
            db,
            user_id=user_id,
            kind=kind,
            title=title,
            body=body,
            link=link,
            payload=payload,
            send_email=send_email,
        )
    except Exception:
        logger.exception("notification_failed kind=%s user_id=%s", kind, user_id)


@router.post(
    "/approvals/inbox/{item_type}/{item_id}/approve",
    operation_id="approvals_inbox_approve",
    summary="Approve an inbox item",
    openapi_extra={"x-permission": "approvals.decide"},
    dependencies=[Depends(require_csrf)],
)
def approvals_inbox_approve(
    item_type: str,
    item_id: int,
    request: Request,
    body: DecisionIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("approvals.decide")),
    db: OrmSession = Depends(get_db),
) -> DecisionOut:
    note = body.decision_note if body else None
    if item_type == "time_off":
        to_row = _get_time_off_for_inbox(db, item_id)
        out = _decide_time_off(db, ctx=ctx, req=request, row=to_row, decision="approve", note=note)
    elif item_type in {"swap", "giveaway", "open_shift_claim"}:
        swap_row = _get_swap_for_inbox(db, item_id)
        actual = _swap_item_type(swap_row)
        if item_type != actual and item_type not in {"swap", "giveaway", "open_shift_claim"}:
            raise ProblemError(status=404, code="not_found", detail="Approval item not found.")
        out = _decide_swap(db, ctx=ctx, req=request, row=swap_row, decision="approve", note=note)
    elif item_type == "availability_change":
        cr_row = _get_change_for_inbox(db, item_id)
        out = _decide_change_request(
            db, ctx=ctx, req=request, row=cr_row, decision="approve", note=note
        )
    else:
        raise ProblemError(status=404, code="not_found", detail="Unknown approval item type.")
    db.commit()
    return out


@router.post(
    "/approvals/inbox/{item_type}/{item_id}/decline",
    operation_id="approvals_inbox_decline",
    summary="Decline an inbox item",
    openapi_extra={"x-permission": "approvals.decide"},
    dependencies=[Depends(require_csrf)],
)
def approvals_inbox_decline(
    item_type: str,
    item_id: int,
    request: Request,
    body: DecisionIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("approvals.decide")),
    db: OrmSession = Depends(get_db),
) -> DecisionOut:
    note = body.decision_note if body else None
    _require_decision_note_for_decline("decline", note)
    if item_type == "time_off":
        to_row = _get_time_off_for_inbox(db, item_id)
        out = _decide_time_off(db, ctx=ctx, req=request, row=to_row, decision="decline", note=note)
    elif item_type in {"swap", "giveaway", "open_shift_claim"}:
        swap_row = _get_swap_for_inbox(db, item_id)
        out = _decide_swap(db, ctx=ctx, req=request, row=swap_row, decision="decline", note=note)
    elif item_type == "availability_change":
        cr_row = _get_change_for_inbox(db, item_id)
        out = _decide_change_request(
            db, ctx=ctx, req=request, row=cr_row, decision="decline", note=note
        )
    else:
        raise ProblemError(status=404, code="not_found", detail="Unknown approval item type.")
    db.commit()
    return out


@router.post(
    "/approvals/inbox/time-off/bulk",
    operation_id="approvals_inbox_time_off_bulk",
    summary="Bulk approve/decline time-off requests",
    openapi_extra={"x-permission": "approvals.decide"},
    dependencies=[Depends(require_csrf)],
)
def approvals_inbox_time_off_bulk(
    request: Request,
    body: BulkTimeOffIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("approvals.decide")),
    db: OrmSession = Depends(get_db),
) -> BulkTimeOffOut:
    # Idempotency-Key accepted per contract; server-side dedupe not yet implemented.
    _ = idempotency_key
    if len(body.ids) > 100:
        raise ProblemError(
            status=422,
            code="bulk_limit_exceeded",
            detail="Bulk time-off decisions are limited to 100 items.",
            errors=[{"field": "ids", "code": "bulk_limit_exceeded", "message": "Max 100 items"}],
        )
    _require_decision_note_for_decline(body.action, body.decision_note)

    results: list[BulkTimeOffResultItem] = []
    succeeded = 0
    for item_id in body.ids:
        nested = db.begin_nested()
        try:
            row = _get_time_off_for_inbox(db, item_id)
            out = _decide_time_off(
                db,
                ctx=ctx,
                req=request,
                row=row,
                decision=body.action,
                note=body.decision_note,
            )
            db.flush()
            nested.commit()
            results.append(BulkTimeOffResultItem(id=item_id, status=out.status, ok=True))
            succeeded += 1
        except ProblemError as err:
            nested.rollback()
            results.append(
                BulkTimeOffResultItem(
                    id=item_id,
                    status=None,
                    ok=False,
                    code=err.code,
                    detail=err.detail,
                )
            )
        except Exception:
            nested.rollback()
            results.append(
                BulkTimeOffResultItem(
                    id=item_id,
                    status=None,
                    ok=False,
                    code="internal_error",
                    detail="Unexpected error.",
                )
            )
    # Audit the bulk action (summary) in the outer transaction.
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="approval.bulk_decide",
        resource_type="time_off_request",
        resource_id=None,
        before=None,
        after={
            "action": body.action,
            "total": len(body.ids),
            "succeeded": succeeded,
            "failed": len(body.ids) - succeeded,
            "ids": body.ids,
        },
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("bulk_time_off outer commit failed")
        # Best-effort: do not mask per-item outcomes with an opaque 500; report commit failure.
        results = [
            BulkTimeOffResultItem(
                id=r.id,
                status=r.status,
                ok=False,
                code="commit_failed",
                detail="Outer transaction commit failed after per-item processing.",
            )
            if r.ok
            else r
            for r in results
        ]
        return BulkTimeOffOut(
            action=body.action,
            total=len(body.ids),
            succeeded=0,
            failed=len(body.ids),
            items=results,
        )
    return BulkTimeOffOut(
        action=body.action,
        total=len(body.ids),
        succeeded=succeeded,
        failed=len(body.ids) - succeeded,
        items=results,
    )


# ---- Open shifts management (B23 / AN-08) ----


class OpenShiftAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_id: int
    schedule_status: str
    site_id: int
    week_start: date
    employee_id: int | None = None
    shift_template_id: int
    date: date
    source: str
    locked: bool
    team_id: int | None = None
    role_id: int | None = None
    shift_block_id: int | None = None


class OpenShiftListOut(BaseModel):
    items: list[OpenShiftAssignmentOut]
    total: int
    limit: int
    offset: int


class AssignOpenShiftIn(BaseModel):
    employee_id: int


def _get_assignment_or_404(db: OrmSession, assignment_id: int) -> ScheduleAssignment:
    row = db.get(ScheduleAssignment, assignment_id)
    if row is None:
        raise ProblemError(status=404, code="not_found", detail="Assignment not found.")
    return row


def _ensure_draft(schedule: Schedule) -> None:
    if schedule.status != ScheduleStatus.DRAFT:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not a draft; published schedules are immutable.",
            errors=[{"field": "schedule_id", "code": "not_draft"}],
        )


def _open_shift_out(db: OrmSession, row: ScheduleAssignment) -> OpenShiftAssignmentOut:
    sched = row.schedule or db.get(Schedule, row.schedule_id)
    assert sched is not None
    st = row.shift_template
    return OpenShiftAssignmentOut(
        id=row.id,
        schedule_id=row.schedule_id,
        schedule_status=sched.status.value,
        site_id=sched.site_id,
        week_start=sched.week_start,
        employee_id=row.employee_id,
        shift_template_id=row.shift_template_id,
        date=row.date,
        source=row.source,
        locked=row.locked,
        team_id=getattr(st, "team_id", None),
        role_id=getattr(st, "role_id", None),
        shift_block_id=getattr(st, "shift_block_id", None),
    )


@open_shifts_router.get(
    "/open-shifts",
    operation_id="open_shifts_manage_list",
    summary="List open shift assignments for a site/week",
    openapi_extra={"x-permission": "open_shifts.read"},
)
def open_shifts_manage_list(
    site_id: int = Query(...),
    week_start: str = Query(...),
    team_id: int | None = None,
    role_id: int | None = None,
    shift_block_id: int | None = None,
    source: str | None = None,
    date: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _ctx: AuthContext = Depends(require_permission("open_shifts.read")),
    db: OrmSession = Depends(get_db),
) -> OpenShiftListOut:
    ws = _parse_date(week_start, "week_start")
    assert ws is not None
    d = _parse_date(date, "date")
    stmt = (
        select(ScheduleAssignment)
        .join(Schedule, Schedule.id == ScheduleAssignment.schedule_id)
        .join(ShiftTemplate, ShiftTemplate.id == ScheduleAssignment.shift_template_id)
        .where(
            Schedule.site_id == site_id,
            Schedule.week_start == ws,
            ScheduleAssignment.employee_id.is_(None),
        )
    )
    # team_id/role_id are not modeled on shift templates/assignments in current schema.
    # Reject explicitly (rather than silently ignoring) so callers don't assume filtering.
    if team_id is not None or role_id is not None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="team_id/role_id filters are not supported for open shifts.",
            errors=[
                *(
                    [{"field": "team_id", "code": "unsupported_filter"}]
                    if team_id is not None
                    else []
                ),
                *(
                    [{"field": "role_id", "code": "unsupported_filter"}]
                    if role_id is not None
                    else []
                ),
            ],
        )
    if shift_block_id is not None:
        stmt = stmt.where(ShiftTemplate.shift_block_id == shift_block_id)
    if source is not None:
        stmt = stmt.where(ScheduleAssignment.source == source)
    if d is not None:
        stmt = stmt.where(ScheduleAssignment.date == d)
    stmt = stmt.order_by(ScheduleAssignment.date.asc(), ScheduleAssignment.id.asc())
    rows = list(db.scalars(stmt).all())
    total = len(rows)
    page = rows[offset : offset + limit]
    return OpenShiftListOut(
        items=[_open_shift_out(db, r) for r in page], total=total, limit=limit, offset=offset
    )


def _find_draft_for_published(db: OrmSession, published: Schedule) -> Schedule | None:
    return db.scalar(
        select(Schedule).where(
            Schedule.site_id == published.site_id,
            Schedule.week_start == published.week_start,
            Schedule.status == ScheduleStatus.DRAFT,
        )
    )


def _resolve_draft_assignment_for_action(
    db: OrmSession,
    *,
    assignment: ScheduleAssignment,
    schedule: Schedule,
    actor_user_id: int | None,
    create_draft_if_published: bool,
) -> tuple[ScheduleAssignment, Schedule, bool]:
    """Return (target_assignment_in_draft, draft_schedule, created_new_draft).

    If schedule is draft, returns the same assignment.
    If published and create_draft_if_published, creates/reuses draft version and
    locates the matching assignment in draft.
    """
    if schedule.status == ScheduleStatus.DRAFT:
        return assignment, schedule, False
    if schedule.status != ScheduleStatus.PUBLISHED or not create_draft_if_published:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail=(
                "Open-shift action requires a draft schedule "
                "(or a published schedule that can be versioned)."
            ),
            errors=[{"field": "schedule_id", "code": "not_draft"}],
        )
    existing_draft = _find_draft_for_published(db, schedule)
    draft = new_version_from_published(
        db, published=schedule, actor_user_id=actor_user_id, idempotent=True
    )
    created = existing_draft is None
    # Find matching assignment in draft (same date, shift_template, employee_id null/source match).
    match = db.scalar(
        select(ScheduleAssignment).where(
            ScheduleAssignment.schedule_id == draft.id,
            ScheduleAssignment.date == assignment.date,
            ScheduleAssignment.shift_template_id == assignment.shift_template_id,
            ScheduleAssignment.employee_id.is_(None)
            if assignment.employee_id is None
            else ScheduleAssignment.employee_id == assignment.employee_id,
            ScheduleAssignment.source == assignment.source,
        )
    )
    if match is None:
        # fallback: match by date+shift_template+null employee
        match = db.scalar(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == draft.id,
                ScheduleAssignment.date == assignment.date,
                ScheduleAssignment.shift_template_id == assignment.shift_template_id,
                ScheduleAssignment.employee_id.is_(None),
            )
        )
    if match is None:
        raise ProblemError(
            status=409,
            code="open_shift_not_assignable",
            detail="Could not locate matching open slot in draft version.",
            errors=[{"code": "open_shift_not_assignable"}],
        )
    return match, draft, created


@open_shifts_router.post(
    "/open-shifts/{assignment_id}/assign",
    operation_id="open_shifts_assign",
    summary="Assign an employee to an open shift (draft; versions published context)",
    openapi_extra={"x-permission": "open_shifts.update"},
    dependencies=[Depends(require_csrf)],
)
def open_shifts_assign(
    assignment_id: int,
    body: AssignOpenShiftIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("open_shifts.update")),
    db: OrmSession = Depends(get_db),
) -> OpenShiftAssignmentOut:
    assignment = _get_assignment_or_404(db, assignment_id)
    schedule = get_schedule_or_404(db, assignment.schedule_id)
    ensure_not_past_date(assignment.date)
    before = {
        "assignment_id": assignment.id,
        "employee_id": assignment.employee_id,
        "schedule_id": schedule.id,
    }

    target, draft, created_draft = _resolve_draft_assignment_for_action(
        db,
        assignment=assignment,
        schedule=schedule,
        actor_user_id=ctx.user.id,
        create_draft_if_published=True,
    )
    if target.employee_id is not None:
        raise ProblemError(
            status=409,
            code="open_shift_not_assignable",
            detail="Assignment is not an open shift.",
            errors=[{"code": "open_shift_not_assignable"}],
        )

    emp = db.get(Employee, body.employee_id)
    if emp is None or emp.archived_at is not None:
        raise ProblemError(status=404, code="not_found", detail="Employee not found.")
    if emp.site_id != draft.site_id:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Employee belongs to a different site.",
            errors=[{"field": "employee_id", "code": "wrong_site"}],
        )

    # Basic hard-constraint check: no duplicate employee-day in draft schedule.
    conflict = db.scalar(
        select(ScheduleAssignment).where(
            ScheduleAssignment.schedule_id == draft.id,
            ScheduleAssignment.employee_id == emp.id,
            ScheduleAssignment.date == target.date,
            ScheduleAssignment.id != target.id,
        )
    )
    if conflict is not None:
        raise ProblemError(
            status=409,
            code="open_shift_not_assignable",
            detail="Employee already has an assignment on this date.",
            errors=[{"code": "open_shift_not_assignable", "field": "employee_id"}],
        )

    manager_scope.ensure_schedule_access(db, ctx.user, draft)
    manager_scope.ensure_employee_access(db, ctx.user, emp)
    scheduling_rules.check_assignment_rules(
        db,
        employee_id=emp.id,
        shift_template_id=target.shift_template_id,
        day=target.date,
    )
    target = update_assignment(
        db,
        schedule=draft,
        assignment=target,
        employee_id=emp.id,
        shift_template_id=target.shift_template_id,
        day=target.date,
        locked=target.locked,
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="open_shift.assign",
        resource_type="schedule_assignment",
        resource_id=target.id,
        before=before,
        after={"assignment_id": target.id, "employee_id": emp.id, "draft_schedule_id": draft.id},
    )
    if created_draft:
        _audit(
            db,
            ctx=ctx,
            req=request,
            action="schedule.new_version",
            resource_type="schedule",
            resource_id=draft.id,
            before={"source_schedule_id": schedule.id, "trigger": "open_shift.assign"},
            after={"id": draft.id, "version": draft.version, "status": draft.status.value},
        )
    db.commit()
    db.refresh(target)
    return _open_shift_out(db, target)


@open_shifts_router.post(
    "/open-shifts/{assignment_id}/discard",
    operation_id="open_shifts_discard",
    summary="Discard a draft open shift assignment",
    openapi_extra={"x-permission": "open_shifts.update"},
    dependencies=[Depends(require_csrf)],
)
def open_shifts_discard(
    assignment_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("open_shifts.update")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    assignment = _get_assignment_or_404(db, assignment_id)
    schedule = get_schedule_or_404(db, assignment.schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    ensure_not_past_date(assignment.date)
    _ensure_draft(schedule)
    if assignment.employee_id is not None:
        raise ProblemError(
            status=409,
            code="open_shift_not_assignable",
            detail="Only open (unassigned) draft slots can be discarded.",
            errors=[{"code": "open_shift_not_assignable"}],
        )
    before = {
        "id": assignment.id,
        "schedule_id": schedule.id,
        "date": str(assignment.date),
        "shift_template_id": assignment.shift_template_id,
        "source": assignment.source,
    }
    delete_assignment(db, schedule=schedule, assignment=assignment)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="open_shift.discard",
        resource_type="schedule_assignment",
        resource_id=assignment_id,
        before=before,
        after=None,
    )
    db.commit()
    return {"deleted": True, "id": assignment_id}


@open_shifts_router.post(
    "/open-shifts/{assignment_id}/make-open-pool",
    operation_id="open_shifts_make_open_pool",
    summary="Mark a shift as open pool (draft; versions published context)",
    openapi_extra={"x-permission": "open_shifts.update"},
    dependencies=[Depends(require_csrf)],
)
def open_shifts_make_open_pool(
    assignment_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("open_shifts.update")),
    db: OrmSession = Depends(get_db),
) -> OpenShiftAssignmentOut:
    assignment = _get_assignment_or_404(db, assignment_id)
    schedule = get_schedule_or_404(db, assignment.schedule_id)
    manager_scope.ensure_schedule_access(db, ctx.user, schedule)
    ensure_not_past_date(assignment.date)
    before = {
        "assignment_id": assignment.id,
        "employee_id": assignment.employee_id,
        "source": assignment.source,
    }

    # For published schedule, create/reuse draft and locate matching assignment.
    if schedule.status == ScheduleStatus.PUBLISHED:
        existing_draft = _find_draft_for_published(db, schedule)
        draft = new_version_from_published(
            db, published=schedule, actor_user_id=ctx.user.id, idempotent=True
        )
        created_draft = existing_draft is None
        # find matching assignment in draft (by same date/shift_template/employee)
        target = db.scalar(
            select(ScheduleAssignment).where(
                ScheduleAssignment.schedule_id == draft.id,
                ScheduleAssignment.date == assignment.date,
                ScheduleAssignment.shift_template_id == assignment.shift_template_id,
                (
                    ScheduleAssignment.employee_id == assignment.employee_id
                    if assignment.employee_id is not None
                    else ScheduleAssignment.employee_id.is_(None)
                ),
            )
        )
        if target is None:
            raise ProblemError(
                status=409,
                code="open_shift_not_assignable",
                detail="Could not locate matching slot in draft version.",
                errors=[{"code": "open_shift_not_assignable"}],
            )
    elif schedule.status == ScheduleStatus.DRAFT:
        target = assignment
        draft = schedule
        created_draft = False
    else:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Schedule is not editable.",
            errors=[{"field": "schedule_id", "code": "not_editable"}],
        )

    # Guard: do not silently unassign an assigned slot.
    if target.employee_id is not None:
        raise ProblemError(
            status=409,
            code="already_assigned",
            detail=(
                "Cannot make an assigned slot open pool; unassign/discard via draft workflow first."
            ),
            errors=[{"field": "assignment_id", "code": "already_assigned"}],
        )

    # Mark as open pool (idempotent if already open).
    target.employee_id = None
    target.source = "open_pool"
    db.add(target)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="open_shift.make_open_pool",
        resource_type="schedule_assignment",
        resource_id=target.id,
        before=before,
        after={
            "assignment_id": target.id,
            "employee_id": None,
            "source": "open_pool",
            "draft_schedule_id": draft.id,
        },
    )
    if created_draft:
        _audit(
            db,
            ctx=ctx,
            req=request,
            action="schedule.new_version",
            resource_type="schedule",
            resource_id=draft.id,
            before={"source_schedule_id": schedule.id, "trigger": "open_shift.make_open_pool"},
            after={"id": draft.id, "version": draft.version, "status": draft.status.value},
        )
    db.commit()
    db.refresh(target)
    return _open_shift_out(db, target)
