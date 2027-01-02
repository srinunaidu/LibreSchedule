# SPDX-License-Identifier: Apache-2.0
"""System status + update-check + backup job helpers (B11)."""

from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.jobs import JobCancelled, JobContext, sanitize_error
from libreschedule.db import get_alembic_head
from libreschedule.models import Job, Setting
from libreschedule.services.backups import (
    BACKUP_KIND,
    BACKUP_RESTORE_KIND,
    describe_backup,
    list_backups,
    verify_backup,
)
from libreschedule.services.settings import default_for, validate_value

logger = logging.getLogger("libreschedule.system_ops")

UPDATE_CHECK_KIND = "update_check"
UPDATE_CHECK_SCOPE = "system:update_check"
UPDATE_CHECK_SCOPE_MANUAL = "update_check:manual"


def _utcnow_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_setting_value(db: OrmSession, key: str) -> dict[str, Any]:
    row = db.get(Setting, key)
    if row is None:
        return default_for(key)
    # merge with defaults so missing keys don't break
    merged = {**default_for(key), **(row.value or {})}
    return merged


def _save_setting_value(
    db: OrmSession, *, key: str, value: dict[str, Any], updated_by: int | None
) -> dict[str, Any]:
    validated = validate_value(key, value)
    row = db.get(Setting, key)
    now = datetime.now(UTC)
    if row is None:
        row = Setting(key=key, value=validated, updated_by=updated_by, updated_at=now)
        db.add(row)
    else:
        row.value = validated
        row.updated_by = updated_by
        row.updated_at = now
    db.flush()
    return validated


def is_update_check_enabled(db: OrmSession) -> tuple[bool, dict[str, Any]]:
    settings = get_settings()
    cfg = _load_setting_value(db, "update_check")
    # env override disables regardless of setting
    if not settings.update_check_enabled:
        return False, cfg
    return bool(cfg.get("enabled", False)), cfg


def perform_update_check(db: OrmSession, *, actor_user_id: int | None) -> dict[str, Any]:
    """Run update check (version-only). Stores result in settings.update_check."""
    settings = get_settings()
    cfg = _load_setting_value(db, "update_check")
    current = settings.app_version or "0.0.0+dev"
    repo = (cfg.get("repo") or settings.update_check_repo or "srinunaidu/LibreSchedule").strip()
    enabled_env = settings.update_check_enabled
    enabled_setting = bool(cfg.get("enabled", False))
    if not enabled_env or not enabled_setting:
        value = {
            **cfg,
            "enabled": bool(enabled_setting),
            "repo": repo,
            "current": current,
            "latest": cfg.get("latest"),
            "checked_at": _utcnow_iso(),
            "compare_url": cfg.get("compare_url"),
            "status": "disabled",
            "last_error": None,
        }
        return _save_setting_value(db, key="update_check", value=value, updated_by=actor_user_id)

    url = settings.update_check_url.strip()
    timeout = float(settings.update_check_timeout_seconds)
    repo_url = f"https://github.com/{repo}"
    result: dict[str, Any] = {
        **cfg,
        "enabled": True,
        "repo": repo,
        "current": current,
        "checked_at": _utcnow_iso(),
        "status": "error",
        "last_error": None,
        "latest": cfg.get("latest"),
        "compare_url": cfg.get("compare_url"),
    }
    try:
        if url:
            data = _fetch_github_json(url, timeout)
            _apply_release_metadata(result, repo, data)
        else:
            releases_url = f"https://api.github.com/repos/{repo}/releases/latest"
            try:
                data = _fetch_github_json(releases_url, timeout)
                _apply_release_metadata(result, repo, data)
            except HTTPError as exc:
                if exc.code != 404:
                    raise
                # Repositories without any published GitHub release return 404
                # for /releases/latest. Fall back to the newest tag, then to a
                # normal "no releases yet" result instead of surfacing an error.
                latest_tag = _fetch_latest_tag(repo, timeout)
                result["latest"] = latest_tag
                result["compare_url"] = (
                    f"{repo_url}/tree/{latest_tag}" if latest_tag else f"{repo_url}/releases"
                )
                result["status"] = "ok"
                result["last_error"] = None
    except HTTPError as exc:
        result["status"] = "error"
        result["last_error"] = f"could not check: HTTP {exc.code}"
        # keep previous latest/compare_url
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        result["status"] = "error"
        result["last_error"] = f"could not check: {type(exc).__name__}"
        # keep previous latest/compare_url
    return _save_setting_value(db, key="update_check", value=result, updated_by=actor_user_id)


def _fetch_github_json(url: str, timeout: float) -> Any:
    req = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "LibreSchedule-UpdateCheck",
        },
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - operator-configurable metadata endpoint
        body = resp.read(1024 * 1024)
    return json.loads(body.decode("utf-8"))


def _apply_release_metadata(result: dict[str, Any], repo: str, data: Any) -> None:
    if not isinstance(data, dict):
        raise ValueError("update check response was not a JSON object")
    tag = str(data.get("tag_name") or data.get("name") or "").strip() or None
    html_url = str(data.get("html_url") or "").strip() or None
    compare_url = html_url
    if not compare_url and tag:
        compare_url = f"https://github.com/{repo}/releases/tag/{tag}"
    result["latest"] = tag
    result["compare_url"] = compare_url
    result["status"] = "ok"
    result["last_error"] = None


def _fetch_latest_tag(repo: str, timeout: float) -> str | None:
    tags_url = f"https://api.github.com/repos/{repo}/tags?per_page=1"
    try:
        data = _fetch_github_json(tags_url, timeout)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    if isinstance(data, list) and data and isinstance(data[0], dict):
        tag = str(data[0].get("name") or "").strip()
        return tag or None
    return None


def get_update_check_summary(db: OrmSession) -> dict[str, Any]:
    cfg = _load_setting_value(db, "update_check")
    settings = get_settings()
    # Ensure current is reported even if never checked
    if not cfg.get("current"):
        cfg["current"] = settings.app_version
    if not settings.update_check_enabled:
        cfg["status"] = "disabled"
        cfg["enabled"] = False
    return cfg


def daily_update_check_scope_key(*, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    day = now.strftime("%Y-%m-%d")
    return f"update_check:daily:{day}"


def enqueue_update_check(
    db: OrmSession,
    *,
    created_by: int | None,
    manual: bool = True,
    now: datetime | None = None,
) -> Job:
    """Enqueue an update_check job. Manual runs use a stable scope to avoid spam."""
    from libreschedule.core.jobs import enqueue_job, register_builtin_handlers

    register_builtin_handlers()
    if manual:
        scope = UPDATE_CHECK_SCOPE_MANUAL
        idempotency_key = None
        # Allow a fresh manual run when no active one exists; scope_key enforces that.
        # Use a unique idempotency_key per request is not desired; scope gives active dedupe.
        # But enqueue_job returns existing on active scope conflict, which is fine.
        payload: dict[str, Any] = {"trigger": "manual"}
    else:
        scope = daily_update_check_scope_key(now=now)
        idempotency_key = scope
        payload = {"trigger": "daily"}
    return enqueue_job(
        db,
        kind=UPDATE_CHECK_KIND,
        payload=payload,
        scope_key=scope,
        idempotency_key=idempotency_key,
        created_by=created_by,
    )


def enqueue_daily_update_check(db: OrmSession, *, now: datetime | None = None) -> Job | None:
    """Enqueue once-per-day update check (idempotent)."""
    return enqueue_update_check(db, created_by=None, manual=False, now=now)


def _deploy_script(name: str) -> Path:
    script = Path(__file__).resolve().parents[3] / "deploy" / name
    if not script.exists():
        script = Path("deploy") / name
    return script


def _job_engine(ctx: JobContext) -> Any:
    from sqlalchemy.engine import Engine

    bind = ctx.db.get_bind()
    return bind if isinstance(bind, Engine) else getattr(bind, "engine", None)


def run_backup_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: run deploy/backup.sh."""
    payload = job.payload or {}
    backup_dir = str(payload.get("backup_dir") or get_settings().backup_dir)
    retention_days = int(payload.get("retention_days") or get_settings().backup_retention_days)
    settings = get_settings()
    script = _deploy_script("backup.sh")
    env = os.environ.copy()
    env["DATABASE_URL"] = settings.database_url
    env["BACKUP_DIR"] = backup_dir
    env["BACKUP_RETENTION_DAYS"] = str(retention_days)
    env["APP_VERSION"] = settings.app_version
    uploads_dir = env.get("UPLOADS_DIR", "uploads")
    env["UPLOADS_DIR"] = uploads_dir
    ctx.set_progress(5, "starting backup")
    proc = subprocess.run(  # noqa: S603
        ["bash", str(script), "--output-dir", backup_dir, "--retention-days", str(retention_days)],
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if proc.returncode != 0:
        # no secrets in stderr surfaced; keep it short
        err = (proc.stderr or proc.stdout or "backup failed").strip().splitlines()[-1][:500]
        raise RuntimeError(err)
    # parse last created path from stdout if present
    out_lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    dest = ""
    for ln in out_lines:
        if ln.startswith("backup: wrote "):
            dest = ln.removeprefix("backup: wrote ").strip()
    backup_id = Path(dest).name if dest else None
    ctx.set_progress(100, "backup complete")
    result: dict[str, Any] = {"ok": True, "backup_id": backup_id, "output_dir": backup_dir}
    if backup_id:
        import contextlib

        with contextlib.suppress(Exception):
            result["backup"] = describe_backup(Path(backup_dir), backup_id)
    return result


def _safe_restore_error(proc: subprocess.CompletedProcess[str]) -> str:
    lines = [
        ln.strip()
        for ln in ((proc.stderr or "") + "\n" + (proc.stdout or "")).splitlines()
        if ln.strip()
    ]
    tail = lines[-1] if lines else "restore failed"
    return tail[:300]


def run_restore_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: verify and run deploy/restore.sh from a verified backup.

    Destructive: the restore replaces the live database schema and uploads.
    The worker transaction is rolled back before the script runs so ``DROP
    SCHEMA`` is not blocked by the job's own transaction locks.
    """
    payload = dict(job.payload or {})
    backup_id = str(payload.get("backup_id") or "")
    backup_dir = str(payload.get("backup_dir") or get_settings().backup_dir)
    actor_id = job.created_by
    job_id = job.id
    request_id_val = payload.get("request_id")
    settings = get_settings()
    ctx.set_progress(1, "verifying backup")
    verification = verify_backup(Path(backup_dir), backup_id)
    if not verification.get("verified"):
        raise RuntimeError("backup verification failed; refusing to restore")
    script = _deploy_script("restore.sh")
    if not script.is_file():
        raise RuntimeError("restore script not available in this runtime")
    bdir = Path(backup_dir).resolve() / backup_id
    if ctx.cancel_requested():
        raise JobCancelled("cancelled")
    ctx.set_progress(5, "starting restore")
    # End the current transaction so the worker holds no locks during restore.
    engine = _job_engine(ctx)
    ctx.db.rollback()
    env = os.environ.copy()
    env["DATABASE_URL"] = settings.database_url
    env["UPLOADS_DIR"] = env.get("UPLOADS_DIR", "uploads")
    proc = subprocess.run(  # noqa: S603
        [
            "bash",
            str(script),
            str(bdir),
            "--database-url",
            settings.database_url,
            "--uploads-dir",
            env["UPLOADS_DIR"],
            "--force",
            "--confirm-restore",
            str(bdir),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(_safe_restore_error(proc))
    result: dict[str, Any] = {
        "ok": True,
        "restored": True,
        "backup_id": backup_id,
        "restore_script_exit": proc.returncode,
    }
    # Best-effort audit in the restored database (the pre-restore audit row is
    # replaced by the backup contents). Never fail a completed restore on audit.
    if engine is not None:
        try:
            from libreschedule.core.audit import write_audit
            from libreschedule.models import User

            with OrmSession(engine) as fresh:
                actor = actor_id if actor_id is not None else None
                if actor is not None and fresh.get(User, actor) is None:
                    actor = None
                write_audit(
                    fresh,
                    action="backup.restore",
                    resource_type="backup",
                    resource_id=None,
                    before=None,
                    after={
                        "backup_id": backup_id,
                        "restored": True,
                        "job_id": job_id,
                        "request_id": str(request_id_val) if request_id_val else None,
                    },
                    actor_user_id=actor,
                    actor_role="admin",
                    request_id=str(request_id_val) if request_id_val else None,
                )
                fresh.commit()
        except Exception:
            logger.warning("backup_restore_audit_failed", exc_info=True)
    return result


def run_update_check_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: perform update check and store result."""
    ctx.set_progress(10, "checking for updates")
    # The handler uses its own short-lived DB operations via the context session.
    value = perform_update_check(ctx.db, actor_user_id=job.created_by)
    ctx.set_progress(100, "update check complete")
    return {"ok": True, "status": value.get("status"), "latest": value.get("latest")}


# ---------------------------------------------------------------------------
# OPS-1: portal-triggered host update (Tier 1)
# ---------------------------------------------------------------------------

SYSTEM_UPDATE_KIND = "system_update"
SYSTEM_UPDATE_SCOPE = "system:update_apply"
_SAFE_UPDATE_ERROR = "Update failed. Check host updater logs on the VPS."


def is_update_apply_enabled() -> bool:
    return bool(get_settings().update_apply_enabled)


def _updater_headers() -> dict[str, str]:
    token = get_settings().updater_token
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _updater_url(path: str) -> str:
    base = (get_settings().updater_url or "http://127.0.0.1:9123").rstrip("/")
    # Safety: only allow loopback or Docker's explicit host-gateway alias.
    from urllib.parse import urlparse

    parsed = urlparse(base)
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1", "host.docker.internal"}:
        raise RuntimeError("updater_url must be loopback or host.docker.internal")
    if parsed.scheme not in {"http", "https"}:
        raise RuntimeError("updater_url scheme not allowed")
    return f"{base}{path}"


def _call_updater(method: str, path: str, *, timeout: float | None = None) -> dict[str, Any]:
    settings = get_settings()
    url = _updater_url(path)
    body = b"{}" if method == "POST" else None
    headers = _updater_headers()
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=body, headers=headers, method=method)
    t = float(timeout if timeout is not None else settings.update_apply_timeout_seconds)
    try:
        with urlopen(req, timeout=t) as resp:  # noqa: S310 - localhost-only validated above
            raw = resp.read(1024 * 256)
    except HTTPError as exc:
        # Read body for structured error but never leak secrets.
        try:
            raw = exc.read(1024 * 256)
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict):
                code = str(data.get("code") or data.get("error") or "updater_error")
                status = str(data.get("status") or "")
                if exc.code == 409:
                    return {"status": status or "running", "conflict": True, "code": code}
                return {"status": "failed", "error": code[:200], "http_status": exc.code}
        except Exception:
            pass
        if exc.code == 409:
            return {"status": "running", "conflict": True}
        return {"status": "failed", "error": f"updater_http_{exc.code}"}
    except (URLError, TimeoutError, OSError) as exc:
        return {"status": "failed", "error": f"updater_unreachable:{type(exc).__name__}"}
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return {"status": "failed", "error": "updater_invalid_response"}
    if not isinstance(data, dict):
        return {"status": "failed", "error": "updater_invalid_response"}
    # Allowlist keys (no secrets)
    out: dict[str, Any] = {}
    for k in (
        "status",
        "run_id",
        "started_at",
        "finished_at",
        "error",
        "code",
        "message",
        "steps",
        "current",
        "latest",
        "current_release",
        "latest_release",
    ):
        if k in data:
            out[k] = data[k]
    # Normalize status
    st = str(out.get("status") or "").lower()
    if st not in {"idle", "running", "succeeded", "failed"}:
        out["status"] = "failed" if out.get("error") else "running"
    # Scrub error message
    if "error" in out and out["error"] is not None:
        out["error"] = str(out["error"])[:300]
    if "message" in out and out["message"] is not None:
        out["message"] = str(out["message"])[:300]
    return out


def _fetch_text(url: str, timeout: float) -> str:
    req = Request(url, headers={"User-Agent": "LibreSchedule-ReleaseNotes"})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - computed from configured GitHub repo metadata
        raw = resp.read(512 * 1024)
    return bytes(raw).decode("utf-8", errors="replace")


def _release_notes_from_docs(repo: str, repo_url: str, timeout: float, out: dict[str, Any]) -> bool:
    """Fallback to docs/releases/vX.Y.Z.md when no GitHub Release exists."""
    try:
        items = _fetch_github_json(
            f"https://api.github.com/repos/{repo}/contents/docs/releases?ref=main", timeout
        )
    except HTTPError as exc:
        if exc.code == 404:
            return False
        raise
    if not isinstance(items, list):
        return False
    candidates: list[tuple[tuple[int, int, int], str, dict[str, Any]]] = []
    for item in items:
        if not isinstance(item, dict) or item.get("type") != "file":
            continue
        name = str(item.get("name") or "")
        if not name.startswith("v") or not name.endswith(".md"):
            continue
        parts = name[1:-3].split(".")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            continue
        versions = (int(parts[0]), int(parts[1]), int(parts[2]))
        candidates.append((versions, name, item))
    if not candidates:
        return False
    _, filename, item = max(candidates, key=lambda c: c[0])
    download_url = str(item.get("download_url") or "").strip()
    if not download_url:
        return False
    body = _fetch_text(download_url, timeout)
    tag = filename[:-3]
    out["tag"] = tag
    out["name"] = tag
    out["body"] = body[:8000]
    out["html_url"] = f"{repo_url}/blob/main/docs/releases/{filename}"
    out["published_at"] = None
    out["status"] = "ok"
    out["error"] = None
    return True


def get_release_notes(*, repo: str | None = None) -> dict[str, Any]:
    """Fetch latest GitHub release notes (server-side, no exec, no secrets)."""
    settings = get_settings()
    repo_name = (repo or settings.update_check_repo or "srinunaidu/LibreSchedule").strip()
    timeout = float(settings.update_check_timeout_seconds)
    repo_url = f"https://github.com/{repo_name}"
    out: dict[str, Any] = {
        "repo": repo_name,
        "tag": None,
        "name": None,
        "body": None,
        "html_url": f"{repo_url}/releases",
        "published_at": None,
        "status": "error",
        "error": None,
    }
    try:
        data = _fetch_github_json(
            f"https://api.github.com/repos/{repo_name}/releases/latest", timeout
        )
        if not isinstance(data, dict):
            raise ValueError("invalid response")
        out["tag"] = str(data.get("tag_name") or "").strip() or None
        out["name"] = str(data.get("name") or "").strip() or None
        body = data.get("body")
        if isinstance(body, str):
            # Cap size; plain text/markdown as-is (frontend renders as text).
            out["body"] = body[:8000]
        out["html_url"] = str(data.get("html_url") or out["html_url"]).strip() or out["html_url"]
        out["published_at"] = str(data.get("published_at") or "").strip() or None
        out["status"] = "ok"
    except HTTPError as exc:
        if exc.code == 404:
            try:
                if _release_notes_from_docs(repo_name, repo_url, timeout, out):
                    return out
            except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                pass
            out["status"] = "none"
            out["error"] = None
        else:
            out["error"] = f"could not fetch release notes: HTTP {exc.code}"
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        out["error"] = f"could not fetch release notes: {type(exc).__name__}"
    return out


def get_latest_system_update_job(db: OrmSession) -> Job | None:
    return db.scalar(
        select(Job).where(Job.kind == SYSTEM_UPDATE_KIND).order_by(Job.id.desc()).limit(1)
    )


def enqueue_system_update(
    db: OrmSession,
    *,
    created_by: int | None,
    request_meta: dict[str, Any] | None = None,
    before: dict[str, Any] | None = None,
) -> Job:
    """Enqueue a system_update job (single active via scope_key)."""
    from libreschedule.core.jobs import enqueue_job, register_builtin_handlers

    register_builtin_handlers()
    payload: dict[str, Any] = {"trigger": "portal"}
    if request_meta:
        # Only safe metadata (no secrets).
        for k in ("request_id", "ip", "user_agent", "actor_role"):
            if k in request_meta and request_meta[k] is not None:
                payload[k] = str(request_meta[k])[:500]
    if before:
        safe_before: dict[str, str] = {}
        for k in ("version", "git_sha", "release", "latest"):
            if before.get(k):
                safe_before[k] = str(before[k])[:200]
        payload["before"] = safe_before
    return enqueue_job(
        db,
        kind=SYSTEM_UPDATE_KIND,
        payload=payload,
        scope_key=SYSTEM_UPDATE_SCOPE,
        idempotency_key=None,
        created_by=created_by,
    )


def _write_system_update_audit(
    db: OrmSession,
    *,
    action: str,
    job: Job,
    actor_user_id: int | None,
    actor_role: str | None,
    request_id_val: str | None,
    ip: str | None,
    user_agent: str | None,
    result: dict[str, Any] | None = None,
) -> None:
    from libreschedule.core.audit import write_audit

    safe_result: dict[str, Any] = {}
    for k in ("status", "error", "code", "run_id", "started_at", "finished_at"):
        if result and k in result and result[k] is not None:
            safe_result[k] = str(result[k])[:300]
    write_audit(
        db,
        action=action,
        resource_type="job",
        resource_id=job.id,
        before=None,
        after={"job_id": job.id, "kind": job.kind, "status": job.status, **safe_result},
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        ip=ip,
        user_agent=user_agent,
        request_id=request_id_val,
    )


def _persist_job_payload(ctx: JobContext, payload: dict[str, Any]) -> None:
    """Persist updater run metadata before the host restarts this worker."""
    from sqlalchemy.engine import Engine

    bind = ctx.db.get_bind()
    engine = bind if isinstance(bind, Engine) else getattr(bind, "engine", None)
    if engine is None:
        ctx.job.payload = payload
        ctx.db.flush()
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE jobs SET payload = CAST(:payload AS jsonb), updated_at = now() "
                "WHERE id = :id AND status = 'running'"
            ),
            {"payload": json.dumps(payload, default=str), "id": ctx.job.id},
        )
    ctx.db.expire(ctx.job, ["payload"])


def _release_snapshot(status_data: dict[str, Any]) -> dict[str, Any]:
    update_check = status_data.get("update_check") or {}
    release = update_check.get("current") or status_data.get("version")
    return {
        "version": status_data.get("version"),
        "git_sha": status_data.get("git_sha"),
        "release": release,
        "latest": update_check.get("latest"),
    }


def run_system_update_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: trigger host updater and poll until terminal/timeout."""
    import time

    settings = get_settings()
    timeout_s = float(settings.update_apply_timeout_seconds)
    poll_s = 2.0
    deadline = time.monotonic() + max(30.0, timeout_s)
    ctx.set_progress(1, "triggering host updater")
    payload = dict(job.payload or {})
    actor_role = str(payload.get("actor_role") or "admin")
    request_id_val = str(payload["request_id"]) if payload.get("request_id") is not None else None
    ip_val = str(payload["ip"]) if payload.get("ip") is not None else None
    ua_val = str(payload["user_agent"]) if payload.get("user_agent") is not None else None
    before = payload.get("before") if isinstance(payload.get("before"), dict) else None
    if not before:
        before = _release_snapshot(get_system_status(ctx.db))
        payload["before"] = before

    def _audit(action: str, result: dict[str, Any]) -> None:
        _write_system_update_audit(
            ctx.db,
            action=action,
            job=job,
            actor_user_id=job.created_by,
            actor_role=actor_role,
            request_id_val=request_id_val,
            ip=ip_val,
            user_agent=ua_val,
            result=result,
        )

    def _audit_fail(err: str) -> None:
        try:
            _audit(
                "system_update.failed",
                {"status": "failed", "error": err[:200], "code": err[:200]},
            )
            ctx.db.flush()
        except Exception:
            logger.warning("system_update.audit_failed_write_error", exc_info=True)

    try:
        updater_run_id = str(payload.get("updater_run_id") or "") or None
        if not updater_run_id:
            trigger = _call_updater("POST", "/update", timeout=min(10.0, timeout_s))
            if trigger.get("conflict"):
                raise RuntimeError("update_already_running")
            if str(trigger.get("status")) == "failed":
                err = str(trigger.get("error") or trigger.get("code") or "updater_rejected")
                raise RuntimeError(err[:200])
            updater_run_id = str(trigger.get("run_id") or "") or None
            if updater_run_id:
                payload["updater_run_id"] = updater_run_id
                payload["updater_started_at"] = trigger.get("started_at")
                _persist_job_payload(ctx, payload)
            ctx.set_progress(10, "update running on host")
        else:
            # Worker restarted during the host update; resume polling the same run.
            ctx.set_progress(10, "update running on host")

        while True:
            ctx.check_cancel()
            if time.monotonic() > deadline:
                raise RuntimeError("update_timeout")
            time.sleep(poll_s)
            st = _call_updater("GET", "/status", timeout=10.0)
            status = str(st.get("status") or "")
            state_run_id = str(st.get("run_id") or "") or None
            if updater_run_id and state_run_id and state_run_id != updater_run_id:
                raise RuntimeError("updater_state_mismatch")
            if status == "succeeded" and (not updater_run_id or state_run_id == updater_run_id):
                ctx.set_progress(100, "update succeeded")
                after_status = get_system_status(ctx.db)
                after_meta = _release_snapshot(after_status)
                before_final = {
                    **(before or {}),
                    "git_sha": st.get("current") or (before or {}).get("git_sha"),
                    "release": st.get("current_release") or (before or {}).get("release"),
                }
                after_final = {
                    "version": settings.app_version,
                    "git_sha": st.get("latest") or settings.git_sha or None,
                    "release": st.get("latest_release")
                    or after_meta.get("latest")
                    or after_meta.get("release")
                    or settings.app_version,
                }
                result = {
                    "ok": True,
                    "status": "succeeded",
                    "run_id": st.get("run_id") or updater_run_id,
                    "started_at": st.get("started_at"),
                    "finished_at": st.get("finished_at"),
                    "before": before_final,
                    "after": after_final,
                    "current": st.get("current"),
                    "latest": st.get("latest"),
                }
                _audit("system_update.succeeded", result)
                return result
            if status == "failed":
                err = str(st.get("error") or st.get("code") or "update_failed")[:200]
                raise RuntimeError(err)
            # running/idle -> keep polling
            ctx.set_progress(50, "update running on host")
    except JobCancelled:
        _audit_fail("cancelled")
        raise
    except Exception as exc:
        _audit_fail(sanitize_error(exc))
        raise


def register_b11_handlers() -> None:
    from libreschedule.core.jobs import is_registered_kind, register_handler

    if not is_registered_kind(BACKUP_KIND):
        register_handler(BACKUP_KIND, run_backup_job)
    if not is_registered_kind(BACKUP_RESTORE_KIND):
        register_handler(BACKUP_RESTORE_KIND, run_restore_job)
    if not is_registered_kind(UPDATE_CHECK_KIND):
        register_handler(UPDATE_CHECK_KIND, run_update_check_job)
    if not is_registered_kind(SYSTEM_UPDATE_KIND):
        register_handler(SYSTEM_UPDATE_KIND, run_system_update_job)


def get_queue_counts(db: OrmSession) -> dict[str, int]:
    rows = db.execute(select(Job.status, func.count()).group_by(Job.status)).all()
    counts = {str(status): int(count) for status, count in rows}
    # ensure known keys present
    for k in ["queued", "running", "failed", "cancelled", "succeeded"]:
        counts.setdefault(k, 0)
    return counts


def get_worker_heartbeat(db: OrmSession, *, stale_seconds: float) -> dict[str, Any]:
    # latest heartbeat among running jobs, and also any running job presence
    latest = db.scalar(select(func.max(Job.heartbeat_at)).where(Job.status == "running"))
    latest_any = db.scalar(select(func.max(Job.heartbeat_at)))
    # consider worker healthy if latest heartbeat is fresh
    now = datetime.now(UTC)
    ref = latest or latest_any
    age_seconds: float | None = None
    healthy = False
    if ref is not None:
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=UTC)
        age_seconds = max(0.0, (now - ref).total_seconds())
        healthy = age_seconds <= max(60.0, stale_seconds)
    else:
        # no heartbeat ever seen; report unknown/not healthy
        healthy = False
    return {
        "last_heartbeat_at": ref.isoformat() if ref is not None else None,
        "age_seconds": age_seconds,
        "healthy": healthy,
    }


def get_last_backup(root: Path) -> dict[str, Any] | None:
    items = list_backups(root)
    if not items:
        return None
    b = items[0]
    return {
        "id": b.get("id"),
        "created_at": b.get("created_at"),
        "checksum_status": b.get("checksum_status"),
    }


def get_system_status(db: OrmSession) -> dict[str, Any]:
    settings = get_settings()
    # DB/migration
    db_ok = True
    migration_current: str | None = None
    try:
        db.execute(text("SELECT 1"))
        try:
            migration_current = (
                db.execute(text("SELECT version_num FROM alembic_version")).scalars().first()
            )
        except Exception:
            migration_current = None
    except Exception:
        db_ok = False
    head = None
    try:
        head = get_alembic_head()
    except Exception:
        head = None

    queue_counts = get_queue_counts(db)
    worker = get_worker_heartbeat(db, stale_seconds=settings.job_stale_seconds)
    backup_root = Path(settings.backup_dir)
    last_backup = get_last_backup(backup_root)
    update_check = get_update_check_summary(db)

    return {
        "version": settings.app_version,
        "git_sha": settings.git_sha or None,
        "db": {
            "reachable": db_ok,
            "migration_current": migration_current,
            "migration_head": head,
            "at_head": (migration_current == head) if (head is not None) else None,
        },
        "worker": worker,
        "queue": queue_counts,
        "last_backup": last_backup,
        "update_check": {
            "status": update_check.get("status"),
            "enabled": update_check.get("enabled"),
            "current": update_check.get("current") or settings.app_version,
            "latest": update_check.get("latest"),
            "checked_at": update_check.get("checked_at"),
            "compare_url": update_check.get("compare_url"),
            "last_error": update_check.get("last_error"),
            "repo": update_check.get("repo"),
        },
    }
