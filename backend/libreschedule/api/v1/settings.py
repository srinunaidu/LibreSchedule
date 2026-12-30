# SPDX-License-Identifier: Apache-2.0
"""Typed settings endpoints (B07)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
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
from libreschedule.models.setting import Setting
from libreschedule.services.settings import (
    KNOWN_KEYS,
    default_for,
    ensure_known_key,
    validate_value,
)

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingValueIn(BaseModel):
    value: dict[str, Any]


class SettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: dict[str, Any]
    is_default: bool = False
    updated_by: int | None = None
    updated_at: datetime | None = None


class SettingsListOut(BaseModel):
    items: list[SettingOut]


def _effective(db: OrmSession, key: str) -> SettingOut:
    ensure_known_key(key)
    row = db.get(Setting, key)
    if row is None:
        return SettingOut(
            key=key,
            value=default_for(key),
            is_default=True,
            updated_by=None,
            updated_at=None,
        )
    return SettingOut(
        key=row.key,
        value=row.value,
        is_default=False,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    key: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action="settings.update",
        resource_type="setting",
        resource_id=None,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


@router.get(
    "",
    operation_id="settings_list",
    summary="List settings with effective values",
    openapi_extra={"x-permission": "settings.read"},
)
def list_settings(
    _ctx: AuthContext = Depends(require_permission("settings.read")),
    db: OrmSession = Depends(get_db),
) -> SettingsListOut:
    # Load all stored rows once.
    rows = {row.key: row for row in db.scalars(select(Setting)).all()}
    items: list[SettingOut] = []
    for key in KNOWN_KEYS:
        row = rows.get(key)
        if row is None:
            items.append(SettingOut(key=key, value=default_for(key), is_default=True))
        else:
            items.append(
                SettingOut(
                    key=row.key,
                    value=row.value,
                    is_default=False,
                    updated_by=row.updated_by,
                    updated_at=row.updated_at,
                )
            )
    return SettingsListOut(items=items)


@router.get(
    "/{key}",
    operation_id="settings_get",
    summary="Get a setting by key",
    openapi_extra={"x-permission": "settings.read"},
)
def get_setting(
    key: str,
    _ctx: AuthContext = Depends(require_permission("settings.read")),
    db: OrmSession = Depends(get_db),
) -> SettingOut:
    return _effective(db, key)


@router.put(
    "/{key}",
    operation_id="settings_update",
    summary="Upsert a setting by key",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "settings.update"},
)
def put_setting(
    key: str,
    payload: SettingValueIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("settings.update")),
    db: OrmSession = Depends(get_db),
) -> SettingOut:
    value = validate_value(key, payload.value)
    row = db.get(Setting, key)
    before = (
        {"key": key, "value": row.value}
        if row is not None
        else {"key": key, "value": default_for(key), "is_default": True}
    )
    now = datetime.now(UTC)
    if row is None:
        row = Setting(key=key, value=value, updated_by=ctx.user.id, updated_at=now)
        db.add(row)
    else:
        row.value = value
        row.updated_by = ctx.user.id
        row.updated_at = now
    db.flush()
    _audit(db, ctx=ctx, req=req, key=key, before=before, after={"key": key, "value": value})
    db.flush()
    db.refresh(row)
    return SettingOut(
        key=row.key,
        value=row.value,
        is_default=False,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )
