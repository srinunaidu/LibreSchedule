# SPDX-License-Identifier: Apache-2.0
"""System status + update-check + backup job helpers (B11)."""

from __future__ import annotations

import json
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
from libreschedule.core.jobs import JobContext
from libreschedule.db import get_alembic_head
from libreschedule.models import Job, Setting
from libreschedule.services.backups import BACKUP_KIND, describe_backup, list_backups
from libreschedule.services.settings import default_for, validate_value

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


def run_backup_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: run deploy/backup.sh."""
    payload = job.payload or {}
    backup_dir = str(payload.get("backup_dir") or get_settings().backup_dir)
    retention_days = int(payload.get("retention_days") or get_settings().backup_retention_days)
    settings = get_settings()
    # script path: repo/deploy/backup.sh (cwd or relative to this file)
    script = Path(__file__).resolve().parents[3] / "deploy" / "backup.sh"
    if not script.exists():
        # fallback: cwd
        script = Path("deploy/backup.sh")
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


def run_update_check_job(ctx: JobContext, job: Job) -> dict[str, Any]:
    """Job handler: perform update check and store result."""
    ctx.set_progress(10, "checking for updates")
    # The handler uses its own short-lived DB operations via the context session.
    value = perform_update_check(ctx.db, actor_user_id=job.created_by)
    ctx.set_progress(100, "update check complete")
    return {"ok": True, "status": value.get("status"), "latest": value.get("latest")}


def register_b11_handlers() -> None:
    from libreschedule.core.jobs import is_registered_kind, register_handler

    if not is_registered_kind(BACKUP_KIND):
        register_handler(BACKUP_KIND, run_backup_job)
    if not is_registered_kind(UPDATE_CHECK_KIND):
        register_handler(UPDATE_CHECK_KIND, run_update_check_job)


def get_queue_counts(db: OrmSession) -> dict[str, int]:
    rows = db.execute(select(Job.status, func.count()).group_by(Job.status)).all()
    counts = {str(status): int(count) for status, count in rows}
    # ensure known keys present
    for k in ["queued", "running", "failed", "cancelled", "succeeded"]:
        counts.setdefault(k, 0)
    return counts


def get_worker_heartbeat(db: OrmSession, *, stale_seconds: float) -> dict[str, Any]:
    # latest heartbeat among running jobs, and also any running job presence
    latest = db.scalar(
        select(func.max(Job.heartbeat_at)).where(Job.status == "running")
    )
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
            migration_current = db.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalars().first()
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
