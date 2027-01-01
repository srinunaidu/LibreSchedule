# SPDX-License-Identifier: Apache-2.0
"""Owner-scoped in-app notifications (B21 / AC-21)."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    get_db,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.errors import ProblemError
from libreschedule.models.notification import Notification

router = APIRouter(tags=["notifications"])


def _encode_cursor(created_at: datetime, notification_id: int) -> str:
    raw = f"{created_at.isoformat()}|{notification_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts_s, id_s = raw.rsplit("|", 1)
        ts = datetime.fromisoformat(ts_s)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return ts, int(id_s)
    except Exception as exc:
        raise ProblemError(
            status=400,
            code="validation_error",
            detail="Invalid cursor.",
            errors=[{"field": "cursor", "code": "invalid_cursor"}],
        ) from exc


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    title: str | None = None
    body: str | None = None
    link: str | None = None
    payload: dict[str, Any] | None = None
    read_at: datetime | None = None
    created_at: datetime


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None = None
    unread_count: int


class ReadAllOut(BaseModel):
    updated: int


def _get_owned_or_404(db: OrmSession, *, notification_id: int, user_id: int) -> Notification:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise ProblemError(status=404, code="not_found", detail="Notification not found.")
    return row


@router.get(
    "/me/notifications",
    operation_id="me_notifications_list",
    summary="List my notifications",
    openapi_extra={"x-permission": "notifications.read_self"},
)
def me_notifications_list(
    cursor: str | None = None,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission("notifications.read_self")),
    db: OrmSession = Depends(get_db),
) -> NotificationListOut:
    stmt = select(Notification).where(Notification.user_id == ctx.user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    if cursor is not None:
        ts, cid = _decode_cursor(cursor)
        stmt = stmt.where(
            (Notification.created_at < ts)
            | ((Notification.created_at == ts) & (Notification.id < cid))
        )
    stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit + 1)
    rows = list(db.scalars(stmt).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        next_cursor = _encode_cursor(last.created_at, last.id)

    unread_count = int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
        )
        or 0
    )
    return NotificationListOut(
        items=[NotificationOut.model_validate(r) for r in rows],
        next_cursor=next_cursor,
        unread_count=unread_count,
    )


@router.get(
    "/me/notifications/{notification_id}",
    operation_id="me_notifications_get",
    summary="Get one of my notifications",
    openapi_extra={"x-permission": "notifications.read_self"},
)
def me_notifications_get(
    notification_id: int,
    ctx: AuthContext = Depends(require_permission("notifications.read_self")),
    db: OrmSession = Depends(get_db),
) -> NotificationOut:
    row = _get_owned_or_404(db, notification_id=notification_id, user_id=ctx.user.id)
    return NotificationOut.model_validate(row)


@router.post(
    "/me/notifications/{notification_id}/read",
    operation_id="me_notifications_read",
    summary="Mark a notification read",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "notifications.update_self"},
)
def me_notifications_read(
    notification_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("notifications.update_self")),
    db: OrmSession = Depends(get_db),
) -> NotificationOut:
    row = _get_owned_or_404(db, notification_id=notification_id, user_id=ctx.user.id)
    if row.read_at is None:
        row.read_at = datetime.now(UTC)
        db.add(row)
        db.flush()
        db.refresh(row)
    return NotificationOut.model_validate(row)


@router.post(
    "/me/notifications/read-all",
    operation_id="me_notifications_read_all",
    summary="Mark all my notifications read",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "notifications.update_self"},
)
def me_notifications_read_all(
    req: Request,
    ctx: AuthContext = Depends(require_permission("notifications.update_self")),
    db: OrmSession = Depends(get_db),
) -> ReadAllOut:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.flush()
    # result.rowcount may be None on some drivers; normalize
    updated = int(result.rowcount or 0)  # type: ignore[attr-defined]
    return ReadAllOut(updated=updated)
