# SPDX-License-Identifier: Apache-2.0
"""Backup endpoints (B11)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.api.v1.schemas import BackupDetail, BackupListOut, JobOut
from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.models import Setting
from libreschedule.services.backups import (
    describe_backup,
    enqueue_backup,
    list_backups,
    resolve_download_path,
)
from libreschedule.services.settings import default_for

router = APIRouter(prefix="/backups", tags=["backups"])


def _backup_config(db: OrmSession) -> tuple[str, int]:
    settings = get_settings()
    row = db.get(Setting, "backup")
    cfg = {**default_for("backup"), **((row.value or {}) if row else {})}
    backup_dir = str(cfg.get("path") or settings.backup_dir)
    retention_days = int(cfg.get("retention_days") or settings.backup_retention_days)
    return backup_dir, retention_days


@router.post(
    "",
    operation_id="backups_create",
    response_model=JobOut,
    summary="Enqueue a backup job (Admin only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "backups.create"},
)
def create_backup(
    request: Request,
    ctx: AuthContext = Depends(require_permission("backups.create")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    backup_dir, retention_days = _backup_config(db)
    job = enqueue_backup(
        db,
        created_by=ctx.user.id,
        backup_dir=backup_dir,
        retention_days=retention_days,
    )
    write_audit(
        db,
        action="backup.create",
        resource_type="backup_job",
        resource_id=job.id,
        before=None,
        after={"job_id": job.id, "kind": job.kind, "scope_key": job.scope_key},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return JobOut.model_validate(job)


@router.get(
    "",
    operation_id="backups_list",
    response_model=BackupListOut,
    summary="List backups (Admin only)",
    openapi_extra={"x-permission": "backups.read"},
)
def get_backups(
    _ctx: AuthContext = Depends(require_permission("backups.read")),
    db: OrmSession = Depends(get_db),
) -> BackupListOut:
    backup_dir, _ = _backup_config(db)
    items = list_backups(Path(backup_dir))
    return BackupListOut(items=[BackupDetail.model_validate(i) for i in items])


@router.get(
    "/{backup_id}",
    operation_id="backups_get",
    response_model=BackupDetail,
    summary="Get backup details (Admin only)",
    openapi_extra={"x-permission": "backups.read"},
)
def get_backup(
    backup_id: str,
    _ctx: AuthContext = Depends(require_permission("backups.read")),
    db: OrmSession = Depends(get_db),
) -> BackupDetail:
    backup_dir, _ = _backup_config(db)
    return BackupDetail.model_validate(describe_backup(Path(backup_dir), backup_id))


@router.get(
    "/{backup_id}/download",
    operation_id="backups_download",
    summary="Download a backup file (Admin only)",
    openapi_extra={"x-permission": "backups.download"},
)
def download_backup(
    backup_id: str,
    request: Request,
    file: str = Query(..., description="File name: db.dump | uploads.tar.zst | manifest.json"),
    ctx: AuthContext = Depends(require_permission("backups.download")),
    db: OrmSession = Depends(get_db),
) -> FileResponse:
    backup_dir, _ = _backup_config(db)
    path = resolve_download_path(Path(backup_dir), backup_id, file)
    write_audit(
        db,
        action="backup.download",
        resource_type="backup",
        resource_id=None,
        before=None,
        after={"backup_id": backup_id, "file": file},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return FileResponse(
        path=str(path),
        filename=f"{backup_id}-{path.name}",
        media_type="application/octet-stream",
    )
