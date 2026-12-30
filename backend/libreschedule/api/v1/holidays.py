# SPDX-License-Identifier: Apache-2.0
"""Holiday calendar endpoints (B07)."""

from __future__ import annotations

from datetime import UTC, datetime
from datetime import date as date_type
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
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
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.errors import ProblemError
from libreschedule.models.holiday import Holiday
from libreschedule.models.org import Site

router = APIRouter(prefix="/holidays", tags=["holidays"])


class HolidayIn(BaseModel):
    site_id: int
    date: date_type
    name: str = Field(min_length=1, max_length=255)


class HolidayPatch(BaseModel):
    site_id: int | None = None
    date: date_type | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)


class HolidayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int
    date: date_type
    name: str
    created_at: datetime
    updated_at: datetime


class HolidayPage(BaseModel):
    items: list[HolidayOut]
    total: int
    page: int
    page_size: int


def _snapshot(h: Holiday) -> dict[str, Any]:
    return {
        "id": h.id,
        "site_id": h.site_id,
        "date": h.date.isoformat(),
        "name": h.name,
    }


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
        resource_type="holiday",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _get_or_404(db: OrmSession, holiday_id: int) -> Holiday:
    obj = db.get(Holiday, holiday_id)
    if obj is None:
        raise ProblemError(status=404, code="not_found", detail="Holiday not found.")
    return obj


def _ensure_site(db: OrmSession, site_id: int) -> None:
    if db.get(Site, site_id) is None:
        raise ProblemError(status=404, code="not_found", detail="Site not found.")


@router.get(
    "",
    operation_id="holidays_list",
    summary="List holidays",
    openapi_extra={"x-permission": "holidays.read"},
)
def list_holidays(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    site_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None),
    date_to: date_type | None = Query(default=None),
    q: str | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("holidays.read")),
    db: OrmSession = Depends(get_db),
) -> HolidayPage:
    stmt = select(Holiday)
    if site_id is not None:
        stmt = stmt.where(Holiday.site_id == site_id)
    if date_from is not None:
        stmt = stmt.where(Holiday.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Holiday.date <= date_to)
    if q:
        stmt = stmt.where(func.lower(Holiday.name).like(f"%{q.lower()}%"))
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(Holiday.date, Holiday.id)
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return HolidayPage(
        **page_response([HolidayOut.model_validate(x) for x in items], total, paging)
    )


@router.post(
    "",
    operation_id="holidays_create",
    summary="Create holiday",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "holidays.create"},
)
def create_holiday(
    payload: HolidayIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("holidays.create")),
    db: OrmSession = Depends(get_db),
) -> HolidayOut:
    _ensure_site(db, payload.site_id)
    obj = Holiday(site_id=payload.site_id, date=payload.date, name=payload.name.strip())
    if not obj.name:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid holiday.",
            errors=[{"field": "name", "code": "string_too_short", "message": "must not be empty"}],
        )
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # could be site fk or unique; site was checked, so unique
        _ensure_site(db, payload.site_id)
        raise ProblemError(
            status=409, code="conflict", detail="Holiday already exists for this site and date."
        ) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.holiday.create",
        resource_id=obj.id,
        before=None,
        after=_snapshot(obj),
    )
    db.flush()
    db.refresh(obj)
    return HolidayOut.model_validate(obj)


@router.get(
    "/{holiday_id}",
    operation_id="holidays_get",
    summary="Get holiday",
    openapi_extra={"x-permission": "holidays.read"},
)
def get_holiday(
    holiday_id: int,
    _ctx: AuthContext = Depends(require_permission("holidays.read")),
    db: OrmSession = Depends(get_db),
) -> HolidayOut:
    return HolidayOut.model_validate(_get_or_404(db, holiday_id))


@router.patch(
    "/{holiday_id}",
    operation_id="holidays_update",
    summary="Update holiday",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "holidays.update"},
)
def update_holiday(
    holiday_id: int,
    payload: HolidayPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("holidays.update")),
    db: OrmSession = Depends(get_db),
) -> HolidayOut:
    obj = _get_or_404(db, holiday_id)
    before = _snapshot(obj)
    data = payload.model_dump(exclude_unset=True)
    if "site_id" in data and data["site_id"] is not None:
        _ensure_site(db, data["site_id"])
        obj.site_id = data["site_id"]
    if "date" in data and data["date"] is not None:
        obj.date = data["date"]
    if "name" in data and data["name"] is not None:
        name = data["name"].strip()
        if not name:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid holiday.",
                errors=[
                    {
                        "field": "name",
                        "code": "string_too_short",
                        "message": "must not be empty",
                    }
                ],
            )
        obj.name = name
    obj.updated_at = datetime.now(UTC)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Holiday already exists for this site and date."
        ) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.holiday.update",
        resource_id=obj.id,
        before=before,
        after=_snapshot(obj),
    )
    db.flush()
    db.refresh(obj)
    return HolidayOut.model_validate(obj)


@router.delete(
    "/{holiday_id}",
    operation_id="holidays_delete",
    summary="Delete holiday",
    status_code=204,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "holidays.delete"},
)
def delete_holiday(
    holiday_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("holidays.delete")),
    db: OrmSession = Depends(get_db),
) -> None:
    obj = _get_or_404(db, holiday_id)
    before = _snapshot(obj)
    db.delete(obj)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.holiday.delete",
        resource_id=holiday_id,
        before=before,
        after=None,
    )
    db.flush()
    return None
