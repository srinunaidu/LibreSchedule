# SPDX-License-Identifier: Apache-2.0
"""Swap/giveaway/open-shift claim endpoints (B22)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field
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
from libreschedule.models.swap import SwapKind, SwapRequest, SwapStatus
from libreschedule.services import admin_ops
from libreschedule.services.swaps import (
    _get_swap_or_404,
    accept_swap_request,
    approve_swap_request,
    create_open_shift_claim,
    create_swap_request,
    decline_swap_request,
    list_my_swap_requests,
    list_open_shifts,
    list_swap_candidates,
    list_swap_requests,
    withdraw_swap_request,
)

router = APIRouter(tags=["swaps"])


def _ensure_swaps_enabled(db: OrmSession) -> None:
    admin_ops.ensure_runtime_flag(
        db, "swaps_enabled", "Swaps and open-shift claims are disabled by an administrator."
    )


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
        resource_type="swap_request",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


class SwapRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_id: int
    requester_employee_id: int
    requester_assignment_id: int
    target_employee_id: int | None = None
    target_assignment_id: int | None = None
    kind: SwapKind
    status: SwapStatus
    reason: str | None = None
    created_at: datetime
    updated_at: datetime
    accepted_at: datetime | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    expires_at: datetime | None = None


class SwapCreateIn(BaseModel):
    requester_assignment_id: int
    kind: SwapKind
    target_employee_id: int | None = None
    target_assignment_id: int | None = None
    reason: str | None = Field(default=None, max_length=1000)


class DecisionIn(BaseModel):
    decision_note: str | None = Field(default=None, max_length=1000)


class SwapListOut(BaseModel):
    items: list[SwapRequestOut]
    total: int
    limit: int
    offset: int


class CandidateOut(BaseModel):
    employee_id: int
    employee_display_name: str
    team_name: str | None = None
    date: date
    shift_template_name: str
    assignment_id: int


class OpenShiftOut(BaseModel):
    assignment_id: int
    schedule_id: int
    date: str
    shift_template_id: int
    shift_template_name: str
    week_start: str


class OpenGiveawayOut(BaseModel):
    swap_request_id: int
    schedule_id: int
    assignment_id: int
    date: str
    shift_template_id: int
    shift_template_name: str
    week_start: str
    requester_employee_id: int


class OpenShiftsOut(BaseModel):
    open_shifts: list[OpenShiftOut]
    giveaways: list[OpenGiveawayOut]


def _ensure_ess_or_own_access(ctx: AuthContext) -> None:
    # permission checks handled by dependency; this is just defensive
    return


def _visible_to_me(ctx: AuthContext, req: SwapRequest) -> bool:
    emp_id = ctx.user.employee_id
    if emp_id is None:
        return False
    return req.requester_employee_id == emp_id or req.target_employee_id == emp_id


@router.get(
    "/me/swap-requests",
    operation_id="me_swap_requests_list",
    summary="List my swap requests",
    openapi_extra={"x-permission": "swap_requests.read_self"},
)
def me_swap_requests_list(
    ctx: AuthContext = Depends(require_permission("swap_requests.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[SwapRequestOut]:
    if ctx.user.employee_id is None:
        return []
    rows = list_my_swap_requests(db, employee_id=int(ctx.user.employee_id))
    return [SwapRequestOut.model_validate(r) for r in rows]


@router.post(
    "/me/swap-requests",
    operation_id="me_swap_requests_create",
    summary="Create swap/giveaway request",
    openapi_extra={"x-permission": "swap_requests.create_self"},
)
def me_swap_requests_create(
    body: SwapCreateIn,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("swap_requests.create_self")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    # Idempotency-Key accepted (contract). Dedupe handled by domain constraints.
    if idempotency_key:
        # best-effort no-op; create path is validated by constraints
        pass
    _ensure_swaps_enabled(db)
    before = None
    row = create_swap_request(
        db,
        actor_user_id=ctx.user.id,
        requester_assignment_id=body.requester_assignment_id,
        kind=body.kind,
        target_employee_id=body.target_employee_id,
        target_assignment_id=body.target_assignment_id,
        reason=body.reason,
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.create",
        resource_id=row.id,
        before=before,
        after={"status": row.status, "kind": row.kind, "schedule_id": row.schedule_id},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)


@router.get(
    "/me/swap-requests/{swap_id}",
    operation_id="me_swap_requests_get",
    summary="Get my swap request",
    openapi_extra={"x-permission": "swap_requests.read_self"},
)
def me_swap_requests_get(
    swap_id: int,
    ctx: AuthContext = Depends(require_permission("swap_requests.read_self")),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    row = _get_swap_or_404(db, swap_id)
    if not _visible_to_me(ctx, row):
        raise ProblemError(status=404, code="not_found", detail="Swap request not found.")
    return SwapRequestOut.model_validate(row)


@router.post(
    "/me/swap-requests/{swap_id}/withdraw",
    operation_id="me_swap_requests_withdraw",
    summary="Withdraw my swap request",
    openapi_extra={"x-permission": "swap_requests.withdraw_self"},
)
def me_swap_requests_withdraw(
    swap_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("swap_requests.withdraw_self")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    _ensure_swaps_enabled(db)
    row = _get_swap_or_404(db, swap_id)
    before = {"status": row.status}
    row = withdraw_swap_request(db, req=row, actor_user_id=ctx.user.id)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.withdraw",
        resource_id=row.id,
        before=before,
        after={"status": row.status},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)


@router.post(
    "/me/swap-requests/{swap_id}/accept",
    operation_id="me_swap_requests_accept",
    summary="Accept a swap/giveaway request",
    openapi_extra={"x-permission": "swap_requests.accept_self"},
)
def me_swap_requests_accept(
    swap_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("swap_requests.accept_self")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    _ensure_swaps_enabled(db)
    row = _get_swap_or_404(db, swap_id)
    # visibility: target or open giveaway in same site (service enforces eligibility)
    before = {"status": row.status, "target_employee_id": row.target_employee_id}
    row = accept_swap_request(db, req=row, actor_user_id=ctx.user.id)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.accept",
        resource_id=row.id,
        before=before,
        after={"status": row.status, "target_employee_id": row.target_employee_id},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)


@router.get(
    "/me/swap-candidates",
    operation_id="me_swap_candidates_list",
    summary="List eligible swap candidates (minimal view)",
    openapi_extra={"x-permission": "swap_requests.read_self"},
)
def me_swap_candidates_list(
    schedule_id: int,
    date: date | None = None,
    shift_template_id: int | None = None,
    ctx: AuthContext = Depends(require_permission("swap_requests.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[CandidateOut]:
    rows = list_swap_candidates(
        db,
        actor_user_id=ctx.user.id,
        schedule_id=schedule_id,
        date_filter=date,
        shift_template_id=shift_template_id,
    )
    return [CandidateOut(**r) for r in rows]


@router.get(
    "/me/open-shifts",
    operation_id="me_open_shifts_list",
    summary="List open shifts and giveaways",
    openapi_extra={"x-permission": "swap_requests.read_self"},
)
def me_open_shifts_list(
    schedule_id: int | None = None,
    ctx: AuthContext = Depends(require_permission("swap_requests.read_self")),
    db: OrmSession = Depends(get_db),
) -> OpenShiftsOut:
    data = list_open_shifts(db, actor_user_id=ctx.user.id, schedule_id=schedule_id)
    return OpenShiftsOut(**data)


@router.post(
    "/me/open-shifts/{assignment_id}/claim",
    operation_id="me_open_shift_claim",
    summary="Claim an open shift",
    openapi_extra={"x-permission": "swap_requests.accept_self"},
)
def me_open_shift_claim(
    assignment_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("swap_requests.accept_self")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    _ensure_swaps_enabled(db)
    before = None
    row = create_open_shift_claim(db, actor_user_id=ctx.user.id, assignment_id=assignment_id)
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.claim",
        resource_id=row.id,
        before=before,
        after={"status": row.status, "assignment_id": assignment_id},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)


# --- Admin/Analyst ---


@router.get(
    "/swap-requests",
    operation_id="swap_requests_list",
    summary="List swap requests",
    openapi_extra={"x-permission": "swap_requests.read"},
)
def swap_requests_list(
    status: SwapStatus | None = None,
    site_id: int | None = None,
    week_start: date | None = None,
    kind: SwapKind | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission("swap_requests.read")),
    db: OrmSession = Depends(get_db),
) -> SwapListOut:
    rows, total = list_swap_requests(
        db,
        status=status,
        site_id=site_id,
        week_start=week_start,
        kind=kind,
        limit=limit,
        offset=offset,
    )
    return SwapListOut(
        items=[SwapRequestOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/swap-requests/{swap_id}",
    operation_id="swap_requests_get",
    summary="Get swap request",
    openapi_extra={"x-permission": "swap_requests.read"},
)
def swap_requests_get(
    swap_id: int,
    ctx: AuthContext = Depends(require_permission("swap_requests.read")),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    row = _get_swap_or_404(db, swap_id)
    return SwapRequestOut.model_validate(row)


@router.post(
    "/swap-requests/{swap_id}/approve",
    operation_id="swap_requests_approve",
    summary="Approve swap request",
    openapi_extra={"x-permission": "swap_requests.decide"},
)
def swap_requests_approve(
    swap_id: int,
    request: Request,
    body: DecisionIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("swap_requests.decide")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    _ensure_swaps_enabled(db)
    row = _get_swap_or_404(db, swap_id)
    before = {"status": row.status}
    row, draft, summary = approve_swap_request(
        db, req=row, actor_user_id=ctx.user.id, decision_note=(body.decision_note if body else None)
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.approve",
        resource_id=row.id,
        before=before,
        after={"status": row.status, "draft_schedule_id": draft.id, "summary": summary},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)


@router.post(
    "/swap-requests/{swap_id}/decline",
    operation_id="swap_requests_decline",
    summary="Decline swap request",
    openapi_extra={"x-permission": "swap_requests.decide"},
)
def swap_requests_decline(
    swap_id: int,
    request: Request,
    body: DecisionIn | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_permission("swap_requests.decide")),
    _csrf: None = Depends(require_csrf),
    db: OrmSession = Depends(get_db),
) -> SwapRequestOut:
    _ensure_swaps_enabled(db)
    row = _get_swap_or_404(db, swap_id)
    before = {"status": row.status}
    row = decline_swap_request(
        db, req=row, actor_user_id=ctx.user.id, decision_note=(body.decision_note if body else None)
    )
    _audit(
        db,
        ctx=ctx,
        req=request,
        action="swap.decline",
        resource_id=row.id,
        before=before,
        after={"status": row.status},
    )
    db.commit()
    db.refresh(row)
    return SwapRequestOut.model_validate(row)
