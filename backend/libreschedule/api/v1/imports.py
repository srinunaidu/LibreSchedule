# SPDX-License-Identifier: Apache-2.0
"""Import wizard endpoints (B12)."""

from __future__ import annotations

import contextlib
import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy import func, select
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
    ImportBatchListOut,
    ImportBatchOut,
    ImportCommitIn,
    ImportMappingIn,
    ImportRowListOut,
    ImportRowOut,
    ImportTypeIn,
    ImportUploadResponse,
)
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import get_job_or_404
from libreschedule.core.jobs import request_cancel as request_job_cancel
from libreschedule.errors import ProblemError
from libreschedule.models import ImportBatch, ImportRow, ImportStatus
from libreschedule.services import admin_ops
from libreschedule.services.imports import (
    TEMPLATES,
    _assert_import_admin,
    _batch_or_404,
    build_error_csv,
    create_batch,
    enqueue_import_job,
    find_committed_duplicate,
    invite_csv_path,
    resolve_stored_path,
    set_batch_mapping,
    set_batch_type,
)

router = APIRouter(prefix="/imports", tags=["imports"])


def _batch_out(batch: ImportBatch) -> ImportBatchOut:
    return ImportBatchOut.model_validate(batch)


def _audit(
    db: OrmSession,
    *,
    action: str,
    batch: ImportBatch,
    ctx: AuthContext,
    request: Request,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="import_batch",
        resource_id=batch.id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )


@router.post(
    "/uploads",
    operation_id="imports_upload",
    response_model=ImportUploadResponse,
    summary="Upload an import file",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.upload"},
)
async def upload_import(
    request: Request,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission("imports.upload")),
    db: OrmSession = Depends(get_db),
) -> ImportUploadResponse:
    admin_ops.ensure_runtime_flag(
        db, "imports_enabled", "Imports are disabled by an administrator."
    )
    content = await file.read()
    filename = file.filename or "upload.csv"
    batch = create_batch(db, filename=filename, content=content, created_by=ctx.user.id)
    # warn if identical sha256 was previously committed for same type later; at upload type unknown.
    # generic warning when any committed batch with same sha exists
    dup = db.scalar(
        select(ImportBatch)
        .where(
            ImportBatch.sha256 == batch.sha256,
            ImportBatch.status == ImportStatus.COMMITTED.value,
            ImportBatch.id != batch.id,
        )
        .order_by(ImportBatch.committed_at.desc())
        .limit(1)
    )
    warning = None
    dup_out = None
    if dup is not None:
        when = dup.committed_at.isoformat() if dup.committed_at else "unknown time"
        warning = f"File already imported at {when} (batch {dup.id})."
        dup_out = _batch_out(dup)
    _audit(
        db,
        action="import.upload",
        batch=batch,
        ctx=ctx,
        request=request,
        after={"filename": filename, "sha256": batch.sha256, "size_bytes": batch.size_bytes},
    )
    db.commit()
    db.refresh(batch)
    return ImportUploadResponse(batch=_batch_out(batch), duplicate_of=dup_out, warning=warning)


@router.get(
    "",
    operation_id="imports_list",
    response_model=ImportBatchListOut,
    summary="List import batches",
    openapi_extra={"x-permission": "imports.read"},
)
def list_imports(
    type: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission("imports.read")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchListOut:
    # Analyst cannot see users-type batches? enforce by hiding
    stmt = select(ImportBatch)
    count_stmt = select(func.count()).select_from(ImportBatch)
    if type:
        stmt = stmt.where(ImportBatch.type == type)
        count_stmt = count_stmt.where(ImportBatch.type == type)
    if status:
        stmt = stmt.where(ImportBatch.status == status)
        count_stmt = count_stmt.where(ImportBatch.status == status)
    if ctx.user.role_code == "analyst":
        stmt = stmt.where((ImportBatch.type.is_(None)) | (ImportBatch.type != "users"))
        count_stmt = count_stmt.where((ImportBatch.type.is_(None)) | (ImportBatch.type != "users"))
    total = int(db.scalar(count_stmt) or 0)
    items = list(
        db.scalars(
            stmt.order_by(ImportBatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return ImportBatchListOut(
        items=[_batch_out(b) for b in items], total=total, page=page, page_size=page_size
    )


@router.get(
    "/templates/{import_type}",
    operation_id="imports_template_download",
    summary="Download import template",
    openapi_extra={"x-permission": "imports.templates.read"},
)
def download_template(
    import_type: str,
    request: Request,
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    ctx: AuthContext = Depends(require_permission("imports.templates.read")),
    db: OrmSession = Depends(get_db),
) -> Response:
    _assert_import_admin(role_code=ctx.user.role_code, import_type=import_type)
    cols = TEMPLATES.get(import_type)
    if cols is None:
        raise ProblemError(
            status=404, code="not_found", detail=f"Unknown import type: {import_type}"
        )
    header = [c[:-1] if c.endswith("*") else c for c in cols]
    if format == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = import_type[:31]
        ws.append(header)
        buf = io.BytesIO()
        wb.save(buf)
        data = buf.getvalue()
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{import_type}_template.xlsx"
    else:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(header)
        data = out.getvalue().encode("utf-8")
        media = "text/csv; charset=utf-8"
        filename = f"{import_type}_template.csv"
    # audit download (template) as import.download per decision
    write_audit(
        db,
        action="import.download",
        resource_type="import_template",
        resource_id=None,
        before=None,
        after={"type": import_type, "format": format},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.commit()
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/{batch_id}",
    operation_id="imports_get",
    response_model=ImportBatchOut,
    summary="Get import batch",
    openapi_extra={"x-permission": "imports.read"},
)
def get_import(
    batch_id: int,
    ctx: AuthContext = Depends(require_permission("imports.read")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    return _batch_out(batch)


@router.post(
    "/{batch_id}/type",
    operation_id="imports_set_type",
    response_model=ImportBatchOut,
    summary="Set import type and suggest mapping",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.manage"},
)
def set_type(
    batch_id: int,
    body: ImportTypeIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.manage")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    admin_ops.ensure_runtime_flag(
        db, "imports_enabled", "Imports are disabled by an administrator."
    )
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=body.type)
    # duplicate committed warning requires explicit confirmation
    dup = find_committed_duplicate(db, import_type=body.type, sha256=batch.sha256)
    if dup is not None and dup.id != batch.id and not body.confirm_duplicate:
        raise ProblemError(
            status=409,
            code="duplicate_import",
            detail=(
                "File already imported at "
                f"{dup.committed_at.isoformat() if dup.committed_at else 'unknown time'} "
                f"(batch {dup.id}). Set confirm_duplicate=true to proceed."
            ),
        )
    before = {"type": batch.type, "status": batch.status}
    batch = set_batch_type(db, batch=batch, import_type=body.type, actor_user_id=ctx.user.id)
    batch.options = {**(batch.options or {}), "confirm_duplicate": bool(body.confirm_duplicate)}
    _audit(
        db,
        action="import.upload",
        batch=batch,
        ctx=ctx,
        request=request,
        before=before,
        after={"type": batch.type, "mapping": batch.mapping},
    )
    db.commit()
    db.refresh(batch)
    return _batch_out(batch)


@router.post(
    "/{batch_id}/mapping",
    operation_id="imports_set_mapping",
    response_model=ImportBatchOut,
    summary="Set column mapping",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.manage"},
)
def set_mapping(
    batch_id: int,
    body: ImportMappingIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.manage")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    admin_ops.ensure_runtime_flag(
        db, "imports_enabled", "Imports are disabled by an administrator."
    )
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    before = {"mapping": batch.mapping}
    batch = set_batch_mapping(db, batch=batch, mapping=body.mapping, actor_user_id=ctx.user.id)
    _audit(
        db,
        action="import.validate",
        batch=batch,
        ctx=ctx,
        request=request,
        before=before,
        after={"mapping": batch.mapping, "stage": "mapping"},
    )
    db.commit()
    db.refresh(batch)
    return _batch_out(batch)


def _enqueue_stage(
    db: OrmSession,
    *,
    batch: ImportBatch,
    kind: str,
    action: str,
    ctx: AuthContext,
    request: Request,
    extra_payload: dict[str, Any] | None = None,
    after_extra: dict[str, Any] | None = None,
) -> ImportBatch:
    admin_ops.ensure_runtime_flag(
        db, "imports_enabled", "Imports are disabled by an administrator."
    )
    if not batch.type:
        raise ProblemError(
            status=400, code="type_required", detail="Import type must be selected first."
        )
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    before = {"status": batch.status}
    job = enqueue_import_job(
        db, kind=kind, batch=batch, created_by=ctx.user.id, payload_extra=extra_payload
    )
    after = {"status": batch.status, "job_id": job.id}
    if after_extra:
        after.update(after_extra)
    _audit(db, action=action, batch=batch, ctx=ctx, request=request, before=before, after=after)
    db.commit()
    db.refresh(batch)
    return batch


@router.post(
    "/{batch_id}/validate",
    operation_id="imports_validate",
    response_model=ImportBatchOut,
    summary="Enqueue validation",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.manage"},
)
def validate_batch(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.manage")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    batch = _batch_or_404(db, batch_id)
    batch = _enqueue_stage(
        db, batch=batch, kind="import.validate", action="import.validate", ctx=ctx, request=request
    )
    return _batch_out(batch)


@router.post(
    "/{batch_id}/dry-run",
    operation_id="imports_dry_run",
    response_model=ImportBatchOut,
    summary="Enqueue dry-run",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.manage"},
)
def dry_run_batch(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.manage")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    batch = _batch_or_404(db, batch_id)
    # blocked when not validated
    if batch.status not in {
        ImportStatus.VALIDATED.value,
        ImportStatus.DRY_RUN_READY.value,
        ImportStatus.FAILED.value,
        ImportStatus.COMMITTED.value,
    }:
        # allow re-dry-run after validated/dry_run_ready; block uploaded
        raise ProblemError(
            status=409, code="invalid_transition", detail="Batch must be validated before dry-run."
        )
    if batch.validated_at is None:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Batch must be validated before dry-run."
        )
    batch = _enqueue_stage(
        db, batch=batch, kind="import.dry_run", action="import.dry_run", ctx=ctx, request=request
    )
    return _batch_out(batch)


@router.post(
    "/{batch_id}/commit",
    operation_id="imports_commit",
    response_model=ImportBatchOut,
    summary="Enqueue commit",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.commit"},
)
def commit_batch(
    batch_id: int,
    body: ImportCommitIn,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.commit")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    admin_ops.ensure_runtime_flag(
        db, "imports_enabled", "Imports are disabled by an administrator."
    )
    if not body.confirm:
        raise ProblemError(
            status=400,
            code="confirmation_required",
            detail="Explicit confirmation is required to commit import.",
        )
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    if body.deactivate_missing and batch.type not in {"employees", "teams"}:
        raise ProblemError(
            status=400,
            code="deactivate_missing_unsupported",
            detail="deactivate_missing is only supported for employees and teams.",
        )
    if batch.status == ImportStatus.COMMITTED.value:
        return _batch_out(batch)  # no-op
    if batch.validated_at is None or batch.status in {ImportStatus.UPLOADED.value}:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Batch must be validated before commit."
        )
    # idempotency key: header takes precedence, body fallback
    idem = request.headers.get("Idempotency-Key") or body.idempotency_key
    if not idem:
        raise ProblemError(
            status=400,
            code="idempotency_key_required",
            detail="Idempotency-Key header is required.",
        )
    # store options
    batch.options = {
        **(batch.options or {}),
        "allow_partial": bool(body.allow_partial),
        "deactivate_missing": bool(body.deactivate_missing),
        "confirm": True,
    }
    extra = {
        "allow_partial": bool(body.allow_partial),
        "deactivate_missing": bool(body.deactivate_missing),
        "idempotency_key": idem,
    }
    before = {
        "status": batch.status,
        "allow_partial": bool((batch.options or {}).get("allow_partial")),
        "deactivate_missing": bool((batch.options or {}).get("deactivate_missing")),
    }
    job = enqueue_import_job(
        db,
        kind="import.commit",
        batch=batch,
        created_by=ctx.user.id,
        payload_extra=extra,
        idempotency_key=f"import-commit:{batch.id}:{idem}",
    )
    after = {
        "status": batch.status,
        "job_id": job.id,
        "allow_partial": body.allow_partial,
        "deactivate_missing": body.deactivate_missing,
        "idempotency_key": idem,
    }
    _audit(
        db,
        action="import.commit",
        batch=batch,
        ctx=ctx,
        request=request,
        before=before,
        after=after,
    )
    db.commit()
    db.refresh(batch)
    return _batch_out(batch)


@router.post(
    "/{batch_id}/cancel",
    operation_id="imports_cancel",
    response_model=ImportBatchOut,
    summary="Cancel an import batch",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "imports.manage"},
)
def cancel_batch(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.manage")),
    db: OrmSession = Depends(get_db),
) -> ImportBatchOut:
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    before = {"status": batch.status}
    # best-effort cancel active job
    for jid in [batch.commit_job_id, batch.dry_run_job_id, batch.validate_job_id]:
        if jid:
            try:
                job = get_job_or_404(db, jid)
                if job.status in {"queued", "running"}:
                    request_job_cancel(db, job)
            except Exception:
                pass
    batch.status = ImportStatus.CANCELLED.value
    from datetime import UTC, datetime

    batch.updated_at = datetime.now(UTC)
    _audit(
        db,
        action="import.cancel",
        batch=batch,
        ctx=ctx,
        request=request,
        before=before,
        after={"status": batch.status},
    )
    db.commit()
    db.refresh(batch)
    return _batch_out(batch)


@router.get(
    "/{batch_id}/rows",
    operation_id="imports_rows",
    response_model=ImportRowListOut,
    summary="List import rows",
    openapi_extra={"x-permission": "imports.read"},
)
def list_rows(
    batch_id: int,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission("imports.read")),
    db: OrmSession = Depends(get_db),
) -> ImportRowListOut:
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    stmt = select(ImportRow).where(ImportRow.batch_id == batch_id)
    count_stmt = select(func.count()).select_from(ImportRow).where(ImportRow.batch_id == batch_id)
    if status:
        stmt = stmt.where(ImportRow.status == status)
        count_stmt = count_stmt.where(ImportRow.status == status)
    total = int(db.scalar(count_stmt) or 0)
    items = list(
        db.scalars(
            stmt.order_by(ImportRow.row_number).offset((page - 1) * page_size).limit(page_size)
        )
    )
    return ImportRowListOut(
        items=[ImportRowOut.model_validate(r) for r in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{batch_id}/errors.csv",
    operation_id="imports_errors_csv",
    summary="Download import errors CSV",
    openapi_extra={"x-permission": "imports.download"},
)
def download_errors_csv(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.download")),
    db: OrmSession = Depends(get_db),
) -> Response:
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    data = build_error_csv(db, batch_id=batch.id)
    _audit(
        db,
        action="import.download",
        batch=batch,
        ctx=ctx,
        request=request,
        after={"kind": "errors_csv"},
    )
    db.commit()
    return Response(
        content=data.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="import-{batch.id}-errors.csv"'},
    )


@router.get(
    "/{batch_id}/file",
    operation_id="imports_download_file",
    summary="Download original import file",
    openapi_extra={"x-permission": "imports.download"},
)
def download_original_file(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("imports.download")),
    db: OrmSession = Depends(get_db),
) -> Response:
    batch = _batch_or_404(db, batch_id)
    _assert_import_admin(role_code=ctx.user.role_code, import_type=batch.type)
    p = resolve_stored_path(batch.stored_path)
    if not p.exists():
        raise ProblemError(
            status=404, code="not_found", detail="Original file is no longer available (purged)."
        )
    data = p.read_bytes()
    _audit(
        db,
        action="import.download",
        batch=batch,
        ctx=ctx,
        request=request,
        after={"kind": "original_file", "filename": batch.filename},
    )
    db.commit()
    # best-effort media type
    media = (
        "text/csv"
        if batch.filename.lower().endswith(".csv")
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{batch.filename}"'},
    )


@router.get(
    "/{batch_id}/invites.csv",
    operation_id="imports_invites_csv",
    summary="Download one-time invite links CSV (Admin only)",
    openapi_extra={"x-permission": "users.invite"},
)
def download_invites_csv(
    batch_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.invite")),
    db: OrmSession = Depends(get_db),
) -> Response:
    batch = _batch_or_404(db, batch_id)
    if ctx.user.role_code != "admin":
        raise ProblemError(status=403, code="forbidden", detail="Admin role required.")
    result = batch.result or {}
    invites = result.get("invites") if isinstance(result, dict) else None
    if not isinstance(invites, dict) or not invites.get("count"):
        raise ProblemError(status=404, code="not_found", detail="No invite CSV for this batch.")
    if invites.get("downloaded_at"):
        raise ProblemError(
            status=410,
            code="invite_csv_already_downloaded",
            detail="Invite CSV was already downloaded.",
        )
    p = invite_csv_path(batch.id)
    if not p.exists():
        raise ProblemError(
            status=404, code="not_found", detail="Invite CSV is no longer available."
        )
    data = p.read_bytes()
    _audit(
        db,
        action="import.download",
        batch=batch,
        ctx=ctx,
        request=request,
        after={"kind": "invites_csv", "count": invites.get("count")},
    )
    # one-time: remove file and mark downloaded
    with contextlib.suppress(Exception):
        p.unlink()
    marker = p.with_suffix(".downloaded")
    with contextlib.suppress(Exception):
        marker.write_text("downloaded")
    from datetime import UTC, datetime

    invites2 = {
        **invites,
        "downloaded_at": datetime.now(UTC).isoformat(),
        "downloaded_by": ctx.user.id,
    }
    batch.result = {**result, "invites": invites2}
    batch.updated_at = datetime.now(UTC)
    db.commit()
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="import-{batch.id}-invites.csv"'},
    )
