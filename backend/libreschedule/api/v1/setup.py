# SPDX-License-Identifier: Apache-2.0
"""Setup wizard, config export/apply, presets (B10)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, UploadFile
from fastapi.responses import JSONResponse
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
from libreschedule.services.setup import (
    CONFIG_VERSION,
    apply_config,
    canonical_json_bytes,
    export_config,
    is_org_configured,
    list_presets,
    load_preset,
    parse_config_document,
    set_setup_completed,
    sha256_bytes,
)

router = APIRouter(prefix="/setup", tags=["setup"])
config_router = APIRouter(prefix="/config", tags=["config"])


class SetupStatusOut(BaseModel):
    configured: bool
    setup_completed: bool
    has_sites: bool


class CompleteOut(BaseModel):
    setup_completed: bool


class PresetMetaOut(BaseModel):
    code: str
    name: str
    description: str = ""
    version: str | None = None


class PresetsOut(BaseModel):
    items: list[PresetMetaOut]


class ApplyOut(BaseModel):
    created: int
    updated: int
    skipped: int
    errors: list[dict[str, Any]]
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    sha256: str
    dry_run: bool = False


class WizardIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    org: dict[str, Any] | None = None
    site: dict[str, Any] | None = None
    teams: list[dict[str, Any]] = Field(default_factory=list)
    job_roles: list[dict[str, Any]] = Field(default_factory=list)
    skills: list[dict[str, Any]] = Field(default_factory=list)
    shift_blocks: list[dict[str, Any]] = Field(default_factory=list)
    shift_templates: list[dict[str, Any]] = Field(default_factory=list)
    shift_patterns: list[dict[str, Any]] = Field(default_factory=list)
    holidays: list[dict[str, Any]] = Field(default_factory=list)
    preset_code: str | None = None
    admin_profile: dict[str, Any] | None = None
    settings: dict[str, dict[str, Any]] = Field(default_factory=dict)


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_type: str,
    before: Any = None,
    after: Any = None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=None,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


def _load_config_payload(
    payload: dict[str, Any] | None,
    file: UploadFile | None,
    raw_body: bytes,
    content_type: str | None,
) -> tuple[dict[str, Any], bytes]:
    if file is not None:
        data = file.file.read()
        name = (file.filename or "").lower()
        return _parse_bytes(data, name, file.content_type), data
    if payload is not None:
        # If it looks like a full config doc, use it; otherwise maybe wrapped.
        if "config" in payload and isinstance(payload["config"], dict) and "version" not in payload:
            doc = payload["config"]
            b = canonical_json_bytes(doc)
            return doc, b
        b = canonical_json_bytes(payload)
        return payload, b
    # raw body fallback
    if raw_body:
        return _parse_bytes(raw_body, "", content_type), raw_body
    raise ProblemError(
        status=422,
        code="validation_error",
        detail="Config document is required.",
        errors=[{"field": "body", "code": "required"}],
    )


def _parse_bytes(data: bytes, name: str, content_type: str | None) -> dict[str, Any]:
    ct = (content_type or "").lower()
    is_yaml = name.endswith((".yaml", ".yml")) or "yaml" in ct
    if is_yaml:
        try:
            import yaml

            obj = yaml.safe_load(data)
        except Exception as e:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Invalid YAML config.",
                errors=[{"field": "file", "code": "invalid_yaml", "message": str(e)}],
            ) from None
        if not isinstance(obj, dict):
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Config document must be an object.",
                errors=[{"field": "file", "code": "type_error"}],
            )
        return obj
    try:
        obj = json.loads(data.decode("utf-8"))
    except Exception as e:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid JSON config.",
            errors=[{"field": "file", "code": "invalid_json", "message": str(e)}],
        ) from None
    if not isinstance(obj, dict):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Config document must be an object.",
            errors=[{"field": "file", "code": "type_error"}],
        )
    return obj


def _apply_payload(
    *,
    db: OrmSession,
    ctx: AuthContext,
    req: Request,
    raw: dict[str, Any],
    raw_bytes: bytes,
    dry_run: bool,
    audit_action: str,
) -> ApplyOut:
    cfg = parse_config_document(raw)
    sha = sha256_bytes(raw_bytes)
    summary = apply_config(db, cfg, actor_user_id=ctx.user.id, dry_run=dry_run)
    summary.sha256 = sha
    if dry_run:
        # Roll back config mutations but still persist the audit event (AC-B10-8).
        db.rollback()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action=audit_action,
        resource_type="config",
        before=None,
        after={
            "sha256": sha,
            "dry_run": dry_run,
            "version": cfg.version,
            "created": summary.created,
            "updated": summary.updated,
            "skipped": summary.skipped,
            "errors": summary.errors,
        },
    )
    db.commit()
    return ApplyOut(**summary.as_dict(), dry_run=dry_run)


@router.get(
    "/status",
    operation_id="setup_status",
    summary="Get setup status",
    openapi_extra={"x-permission": "setup.read"},
)
def get_setup_status(
    _ctx: AuthContext = Depends(require_permission("setup.read")),
    db: OrmSession = Depends(get_db),
) -> SetupStatusOut:
    configured, setup_completed, has_sites = is_org_configured(db)
    return SetupStatusOut(
        configured=configured, setup_completed=setup_completed, has_sites=has_sites
    )


@router.post(
    "/complete",
    operation_id="setup_complete",
    summary="Mark setup as completed",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "setup.write"},
)
def post_setup_complete(
    req: Request,
    ctx: AuthContext = Depends(require_permission("setup.write")),
    db: OrmSession = Depends(get_db),
) -> CompleteOut:
    before_cfg, _, _ = is_org_configured(db)
    before = {"configured": before_cfg}
    set_setup_completed(db, actor_user_id=ctx.user.id, completed=True)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="setup.complete",
        resource_type="setting",
        before=before,
        after={"setup_completed": True},
    )
    db.commit()
    return CompleteOut(setup_completed=True)


@router.get(
    "/export",
    operation_id="setup_export",
    summary="Export org config (declarative JSON v1)",
    openapi_extra={"x-permission": "config.export"},
)
def get_setup_export(
    req: Request,
    format: str = Query(default="json"),
    ctx: AuthContext = Depends(require_permission("config.export")),
    db: OrmSession = Depends(get_db),
) -> JSONResponse:
    if format != "json":
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Only format=json is supported.",
            errors=[{"field": "format", "code": "unsupported", "message": "use json"}],
        )
    doc = export_config(db)
    raw = canonical_json_bytes(doc)
    sha = sha256_bytes(raw)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="config.export",
        resource_type="config",
        before=None,
        after={"sha256": sha, "version": doc.get("version")},
    )
    db.commit()
    return JSONResponse(content=doc, headers={"X-Config-SHA256": sha})


@router.get(
    "/presets",
    operation_id="setup_presets_list",
    summary="List built-in setup presets",
    openapi_extra={"x-permission": "setup.read"},
)
def get_presets(
    _ctx: AuthContext = Depends(require_permission("setup.read")),
) -> PresetsOut:
    return PresetsOut(items=[PresetMetaOut(**p) for p in list_presets()])


@router.get(
    "/presets/{code}",
    operation_id="setup_preset_get",
    summary="Get a built-in setup preset document",
    openapi_extra={"x-permission": "setup.read"},
)
def get_preset(
    code: str,
    _ctx: AuthContext = Depends(require_permission("setup.read")),
) -> JSONResponse:
    return JSONResponse(content=load_preset(code))


async def _read_json_body(req: Request) -> tuple[dict[str, Any], bytes]:
    ct = (req.headers.get("content-type") or "").lower()
    body = await req.body()
    if "multipart/form-data" in ct:
        # Simple multipart handling via form
        form = await req.form()
        upload = form.get("file")
        if upload is None:
            # maybe config field
            cfg_field = form.get("config")
            if isinstance(cfg_field, str):
                data = cfg_field.encode("utf-8")
                return _parse_bytes(data, "", "application/json"), data
            raise ProblemError(
                status=422,
                code="validation_error",
                detail="Missing config file.",
                errors=[{"field": "file", "code": "required"}],
            )
        # upload is UploadFile
        filename = getattr(upload, "filename", "") or ""
        content_type = getattr(upload, "content_type", None)
        data = await upload.read()  # type: ignore[union-attr]
        return _parse_bytes(data, filename, content_type), data
    if not body:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Config document is required.",
            errors=[{"field": "body", "code": "required"}],
        )
    # try json
    try:
        obj = json.loads(body.decode("utf-8"))
    except Exception:
        # maybe yaml
        return _parse_bytes(body, "", ct), body
    if not isinstance(obj, dict):
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Config document must be an object.",
            errors=[{"field": "body", "code": "type_error"}],
        )
    return obj, body


@router.post(
    "/apply",
    operation_id="setup_apply",
    summary="Validate/apply declarative config (dry_run supported)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "config.apply"},
)
async def post_setup_apply(
    req: Request,
    dry_run: bool = Query(default=False),
    ctx: AuthContext = Depends(require_permission("config.apply")),
    db: OrmSession = Depends(get_db),
) -> ApplyOut:
    idem = (req.headers.get("Idempotency-Key") or "").strip()
    if not idem:
        raise ProblemError(
            status=400,
            code="idempotency_key_required",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    raw, raw_bytes = await _read_json_body(req)
    return _apply_payload(
        db=db,
        ctx=ctx,
        req=req,
        raw=raw,
        raw_bytes=raw_bytes,
        dry_run=dry_run,
        audit_action="config.apply",
    )


@router.post(
    "/validate",
    operation_id="setup_validate",
    summary="Validate declarative config (dry-run, no mutation)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "config.apply"},
)
async def post_setup_validate(
    req: Request,
    ctx: AuthContext = Depends(require_permission("config.apply")),
    db: OrmSession = Depends(get_db),
) -> ApplyOut:
    raw, raw_bytes = await _read_json_body(req)
    return _apply_payload(
        db=db,
        ctx=ctx,
        req=req,
        raw=raw,
        raw_bytes=raw_bytes,
        dry_run=True,
        audit_action="config.validate",
    )


def _build_wizard_config(payload: WizardIn) -> dict[str, Any]:
    # If preset_code provided, start from preset and overlay explicit fields.
    if payload.preset_code:
        base = load_preset(payload.preset_code)
    else:
        base = {
            "version": CONFIG_VERSION,
            "settings": {},
            "sites": [],
            "teams": [],
            "job_roles": [],
            "skills": [],
            "shift_blocks": [],
            "shift_templates": [],
            "shift_patterns": [],
            "holidays": [],
        }
    # Overlay
    if payload.org is not None:
        base["org"] = payload.org
        # keep settings.org in sync
        settings = dict(base.get("settings") or {})
        org_settings = dict(settings.get("org") or {})
        org_settings.update(
            {
                k: v
                for k, v in payload.org.items()
                if k in ("name", "default_timezone", "brand_name")
            }
        )
        settings["org"] = org_settings
        base["settings"] = settings
    if payload.settings:
        settings = dict(base.get("settings") or {})
        for k, v in payload.settings.items():
            if isinstance(v, dict):
                merged = dict(settings.get(k) or {})
                merged.update(v)
                settings[k] = merged
        base["settings"] = settings
    # Scalar list fields: if non-empty replace; if empty keep preset (wizard may omit).
    for name in (
        "sites",
        "teams",
        "job_roles",
        "skills",
        "shift_blocks",
        "shift_templates",
        "shift_patterns",
        "holidays",
    ):
        val = getattr(payload, name)
        if val:
            base[name] = val
    # If a single site was provided, ensure it exists in list
    if payload.site is not None:
        base["sites"] = [payload.site]
        # if preset had different site_code, remap references
        # (best-effort: if there's exactly one site in preset, remap its code)
    base["version"] = CONFIG_VERSION
    return base


@router.post(
    "/wizard",
    operation_id="setup_wizard_apply",
    summary="Apply setup wizard (atomic, idempotent)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "setup.write"},
)
def post_setup_wizard(
    payload: WizardIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("setup.write")),
    db: OrmSession = Depends(get_db),
) -> ApplyOut:
    configured, _, _ = is_org_configured(db)
    # Owner decision 2 allows re-open from settings (idempotent apply). We treat as idempotent:
    # if already configured, still allow apply (idempotent) but do not fail with 409.
    raw = _build_wizard_config(payload)
    cfg = parse_config_document(raw)
    raw_bytes = canonical_json_bytes(raw)
    sha = sha256_bytes(raw_bytes)

    # Optional admin profile update (display name only, current user)
    if payload.admin_profile and isinstance(payload.admin_profile.get("display_name"), str):
        new_name = payload.admin_profile["display_name"].strip()
        if new_name:
            ctx.user.display_name = new_name[:255]
            db.add(ctx.user)
            db.flush()

    summary = apply_config(db, cfg, actor_user_id=ctx.user.id, dry_run=False)
    summary.sha256 = sha
    # Mark setup completed
    set_setup_completed(db, actor_user_id=ctx.user.id, completed=True)
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="setup.wizard.complete",
        resource_type="config",
        before={"configured": configured},
        after={
            "sha256": sha,
            "version": cfg.version,
            "created": summary.created,
            "updated": summary.updated,
            "skipped": summary.skipped,
            "errors": summary.errors,
            "setup_completed": True,
        },
    )
    db.commit()
    return ApplyOut(**summary.as_dict(), dry_run=False)


# --- Contract-compatible /config aliases (AC-B10-3/4/5/6) ---


@config_router.get(
    "/export",
    operation_id="config_export",
    summary="Export org config (declarative JSON v1)",
    openapi_extra={"x-permission": "config.export"},
)
def config_export(
    req: Request,
    format: str = Query(default="json"),
    ctx: AuthContext = Depends(require_permission("config.export")),
    db: OrmSession = Depends(get_db),
) -> JSONResponse:
    return get_setup_export(req=req, format=format, ctx=ctx, db=db)


@config_router.post(
    "/validate",
    operation_id="config_validate",
    summary="Validate config (dry-run, no mutation)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "config.apply"},
)
async def config_validate(
    req: Request,
    ctx: AuthContext = Depends(require_permission("config.apply")),
    db: OrmSession = Depends(get_db),
) -> ApplyOut:
    return await post_setup_validate(req=req, ctx=ctx, db=db)


@config_router.post(
    "/apply",
    operation_id="config_apply",
    summary="Apply config (idempotent upsert)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "config.apply"},
)
async def config_apply(
    req: Request,
    dry_run: bool = Query(default=False),
    ctx: AuthContext = Depends(require_permission("config.apply")),
    db: OrmSession = Depends(get_db),
) -> ApplyOut:
    idem = (req.headers.get("Idempotency-Key") or "").strip()
    if not idem:
        raise ProblemError(
            status=400,
            code="idempotency_key_required",
            detail="Idempotency-Key header is required.",
            errors=[{"field": "Idempotency-Key", "code": "required"}],
        )
    return await post_setup_apply(req=req, dry_run=dry_run, ctx=ctx, db=db)


@config_router.get(
    "/presets",
    operation_id="config_presets_list",
    summary="List built-in config presets",
    openapi_extra={"x-permission": "setup.read"},
)
def config_presets(
    _ctx: AuthContext = Depends(require_permission("setup.read")),
) -> PresetsOut:
    return get_presets(_ctx=_ctx)


@config_router.get(
    "/presets/{code}",
    operation_id="config_preset_get",
    summary="Get a built-in config preset",
    openapi_extra={"x-permission": "setup.read"},
)
def config_preset_get(
    code: str,
    _ctx: AuthContext = Depends(require_permission("setup.read")),
) -> JSONResponse:
    return get_preset(code=code, _ctx=_ctx)
