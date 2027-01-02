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
from libreschedule.api.v1.schemas import (
    BackupDetail,
    BackupListOut,
    BackupRestoreIn,
    BackupRestorePreviewOut,
    BackupVerifyOut,
    JobOut,
)
from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.errors import ProblemError
from libreschedule.models import Setting
from libreschedule.services.backups import (
    active_restore_job,
    describe_backup,
    enqueue_backup,
    enqueue_backup_restore,
    list_backups,
    preview_restore,
    resolve_download_path,
    verify_backup,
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


def _maintenance_mode(db: OrmSession) -> bool:
    row = db.get(Setting, "runtime")
    runtime = {**default_for("runtime"), **((row.value or {}) if row else {})}
    return bool(runtime.get("maintenance_mode"))


@router.get(
    "/{backup_id}/verify",
    operation_id="backups_verify",
    response_model=BackupVerifyOut,
    summary="Verify a backup's files and checksums (Admin only)",
    openapi_extra={"x-permission": "backups.read"},
)
def verify_backup_endpoint(
    backup_id: str,
    _ctx: AuthContext = Depends(require_permission("backups.read")),
    db: OrmSession = Depends(get_db),
) -> BackupVerifyOut:
    backup_dir, _ = _backup_config(db)
    return BackupVerifyOut.model_validate(verify_backup(Path(backup_dir), backup_id))


@router.get(
    "/{backup_id}/restore-preview",
    operation_id="backups_restore_preview",
    response_model=BackupRestorePreviewOut,
    summary="Preview a backup restore and compatibility (Admin only)",
    openapi_extra={"x-permission": "backups.read"},
)
def restore_preview_endpoint(
    backup_id: str,
    _ctx: AuthContext = Depends(require_permission("backups.read")),
    db: OrmSession = Depends(get_db),
) -> BackupRestorePreviewOut:
    backup_dir, _ = _backup_config(db)
    preview = preview_restore(
        db,
        Path(backup_dir),
        backup_id,
        app_version=get_settings().app_version,
        maintenance_mode=_maintenance_mode(db),
    )
    return BackupRestorePreviewOut.model_validate(preview)


@router.post(
    "/{backup_id}/restore",
    operation_id="backups_restore",
    response_model=JobOut,
    status_code=202,
    summary="Restore a verified backup (Admin only; destructive, explicit confirmation)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "backups.restore"},
)
def restore_backup_endpoint(
    backup_id: str,
    payload: BackupRestoreIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("backups.restore")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    expected_phrase = f"RESTORE {backup_id}"
    if payload.confirm_backup_id != backup_id:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="confirm_backup_id must match the backup being restored.",
        )
    if payload.confirm_phrase.strip() != expected_phrase:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"Confirmation phrase must be exactly: {expected_phrase}",
        )
    if not payload.acknowledge_data_loss:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="You must acknowledge that restore replaces all current data.",
        )

    backup_dir, _ = _backup_config(db)
    root = Path(backup_dir)
    preview = preview_restore(
        db,
        root,
        backup_id,
        app_version=get_settings().app_version,
        maintenance_mode=_maintenance_mode(db),
    )
    if not preview["verification"]["verified"]:
        raise ProblemError(
            status=409,
            code="backup_not_verified",
            detail="Backup verification failed; restore refused.",
        )
    if not preview["compatibility"]["revision_matches"]:
        raise ProblemError(
            status=409,
            code="revision_mismatch",
            detail="Backup DB revision does not match the current database revision.",
        )
    if not preview["current"]["maintenance_mode"]:
        raise ProblemError(
            status=409,
            code="maintenance_required",
            detail="Enable maintenance mode before restoring a backup.",
        )
    active = active_restore_job(db)
    if active is not None:
        raise ProblemError(
            status=409,
            code="conflict",
            detail="A restore is already queued or running.",
        )

    job = enqueue_backup_restore(
        db,
        backup_id=backup_id,
        backup_dir=str(root.resolve()),
        created_by=ctx.user.id,
        request_id=request_id(request),
    )
    write_audit(
        db,
        action="backup.restore.requested",
        resource_type="backup",
        resource_id=None,
        before={
            "backup_id": backup_id,
            "current_db_revision": preview["current"]["db_revision"],
            "maintenance_mode": True,
        },
        after={
            "backup_id": backup_id,
            "job_id": job.id,
            "kind": job.kind,
            "status": job.status,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.flush()
    return JobOut.model_validate(job)
