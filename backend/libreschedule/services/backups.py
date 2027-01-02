# SPDX-License-Identifier: Apache-2.0
"""Backup directory inspection and job enqueue helpers (B11)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.jobs import enqueue_job
from libreschedule.errors import ProblemError

BACKUP_ID_RE = re.compile(r"^\d{8}T\d{6}Z$")
ALLOWED_DOWNLOAD_FILES = {"db.dump", "uploads.tar.zst", "manifest.json"}
REQUIRED_BACKUP_FILES = ("db.dump", "uploads.tar.zst", "manifest.json", "SHA256SUMS")
BACKUP_KIND = "backup"
BACKUP_SCOPE_MANUAL = "backup:manual"
BACKUP_RESTORE_KIND = "backup_restore"
BACKUP_RESTORE_SCOPE = "backup:restore"
_SAFE_TABLE_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class BackupFileInfo:
    name: str
    size_bytes: int | None
    sha256: str | None


def _safe_backup_dir(root: Path, backup_id: str) -> Path:
    if not BACKUP_ID_RE.fullmatch(backup_id):
        raise ProblemError(status=404, code="not_found", detail="Backup not found.")
    root_resolved = root.resolve()
    candidate = (root_resolved / backup_id).resolve()
    if candidate.parent != root_resolved:
        raise ProblemError(status=404, code="not_found", detail="Backup not found.")
    if not candidate.is_dir():
        raise ProblemError(status=404, code="not_found", detail="Backup not found.")
    return candidate


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _checksum_status(backup_dir: Path) -> str:
    sums_path = backup_dir / "SHA256SUMS"
    if not sums_path.exists():
        return "missing"
    try:
        lines = [
            ln.strip() for ln in sums_path.read_text(encoding="utf-8").splitlines() if ln.strip()
        ]
    except Exception:
        return "invalid"
    if not lines:
        return "invalid"
    import hashlib

    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            return "invalid"
        expected = parts[0]
        name = parts[-1].lstrip("*")
        target = (backup_dir / name).resolve()
        if target.parent != backup_dir.resolve() or not target.is_file():
            return "missing"
        h = hashlib.sha256()
        with target.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() != expected:
            return "invalid"
    return "verified"


def describe_backup(root: Path, backup_id: str) -> dict[str, Any]:
    bdir = _safe_backup_dir(root, backup_id)
    manifest = _read_manifest(bdir / "manifest.json")
    files = []
    manifest_files = {f.get("name"): f for f in manifest.get("files", []) if isinstance(f, dict)}
    # Always report known files if present.
    names = ["db.dump", "uploads.tar.zst", "manifest.json", "SHA256SUMS"]
    seen: set[str] = set()
    for name in names:
        p = bdir / name
        if p.exists():
            seen.add(name)
            mf = manifest_files.get(name, {})
            files.append(
                {
                    "name": name,
                    "size_bytes": p.stat().st_size,
                    "sha256": mf.get("sha256"),
                }
            )
    # include any other regular files (unlikely) except hidden
    for p in sorted(bdir.iterdir()):
        if p.name in seen or not p.is_file():
            continue
        files.append({"name": p.name, "size_bytes": p.stat().st_size, "sha256": None})

    total_size = sum(int(f["size_bytes"] or 0) for f in files)
    created_at = manifest.get("created_at")
    if not created_at:
        # fallback from dir name
        try:
            created_at = (
                datetime.strptime(backup_id, "%Y%m%dT%H%M%SZ")
                .replace(tzinfo=UTC)
                .isoformat()
                .replace("+00:00", "Z")
            )
        except Exception:
            created_at = None
    return {
        "id": backup_id,
        "created_at": created_at,
        "app_version": manifest.get("app_version"),
        "db_revision": manifest.get("db_revision"),
        "checksum_status": _checksum_status(bdir),
        "total_size_bytes": total_size,
        "files": files,
        "row_counts": manifest.get("row_counts") or {},
    }


def list_backups(root: Path) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    items: list[dict[str, Any]] = []
    for child in root.iterdir():
        if not child.is_dir() or not BACKUP_ID_RE.fullmatch(child.name):
            continue
        try:
            items.append(describe_backup(root, child.name))
        except ProblemError:
            continue
    # newest-first by id (timestamp format sorts lexicographically)
    items.sort(key=lambda x: str(x.get("id", "")), reverse=True)
    return items


def resolve_download_path(root: Path, backup_id: str, filename: str) -> Path:
    if filename not in ALLOWED_DOWNLOAD_FILES:
        raise ProblemError(status=404, code="not_found", detail="Backup file not found.")
    bdir = _safe_backup_dir(root, backup_id)
    path = (bdir / filename).resolve()
    if path.parent != bdir.resolve() or not path.is_file():
        raise ProblemError(status=404, code="not_found", detail="Backup file not found.")
    return path


def enqueue_backup(
    db: OrmSession,
    *,
    created_by: int | None,
    backup_dir: str,
    retention_days: int,
) -> Any:
    # idempotent while one is queued/running via scope_key
    return enqueue_job(
        db,
        kind=BACKUP_KIND,
        payload={"backup_dir": backup_dir, "retention_days": retention_days},
        scope_key=BACKUP_SCOPE_MANUAL,
        created_by=created_by,
    )


def verify_backup(root: Path, backup_id: str) -> dict[str, Any]:
    """Verify backup integrity (files present, checksums match, manifest readable)."""
    bdir = _safe_backup_dir(root, backup_id)
    missing = [name for name in REQUIRED_BACKUP_FILES if not (bdir / name).is_file()]
    checksum_status = _checksum_status(bdir) if "SHA256SUMS" not in missing else "missing"
    manifest = _read_manifest(bdir / "manifest.json") if "manifest.json" not in missing else {}
    manifest_ok = bool(manifest)
    verified = checksum_status == "verified" and not missing and manifest_ok
    return {
        "backup_id": backup_id,
        "verified": verified,
        "checksum_status": checksum_status,
        "missing_files": missing,
        "manifest_ok": manifest_ok,
        "files": [
            {"name": p.name, "size_bytes": p.stat().st_size}
            for p in sorted(bdir.iterdir())
            if p.is_file()
        ],
    }


def _current_db_revision(db: OrmSession) -> str | None:
    try:
        value = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        return str(value) if value is not None else None
    except Exception:
        db.rollback()
        return None


def _safe_row_counts(db: OrmSession, tables: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in tables:
        if not _SAFE_TABLE_RE.fullmatch(table):
            continue
        exists = db.execute(text("SELECT to_regclass(:name)"), {"name": f"public.{table}"}).scalar()
        if exists is None:
            continue
        try:
            value = db.execute(text(f'SELECT count(*) FROM "{table}"')).scalar()
            counts[table] = int(value or 0)
        except Exception:
            db.rollback()
    return counts


def preview_restore(
    db: OrmSession,
    root: Path,
    backup_id: str,
    *,
    app_version: str | None = None,
    maintenance_mode: bool = False,
) -> dict[str, Any]:
    """Return non-destructive restore preview: verification, compatibility and impact."""
    verification = verify_backup(root, backup_id)
    desc = describe_backup(root, backup_id)
    manifest = _read_manifest(_safe_backup_dir(root, backup_id) / "manifest.json")
    backup_revision = manifest.get("db_revision")
    current_revision = _current_db_revision(db)
    manifest_tables = [
        t
        for t in (manifest.get("row_counts") or {})
        if isinstance(t, str) and _SAFE_TABLE_RE.fullmatch(t)
    ]
    current_counts = _safe_row_counts(db, manifest_tables)
    manifest_counts = {
        str(k): v
        for k, v in (manifest.get("row_counts") or {}).items()
        if isinstance(k, str) and _SAFE_TABLE_RE.fullmatch(k)
    }
    revision_matches = bool(backup_revision) and backup_revision == current_revision
    warnings: list[str] = []
    if not verification["verified"]:
        warnings.append("Backup checksum verification failed or required files are missing.")
    if not revision_matches:
        warnings.append("Backup DB revision does not match the current database revision.")
    if not maintenance_mode:
        warnings.append(
            "Maintenance mode is required before restoring to prevent concurrent writes."
        )
    warnings.append(
        "Restoring replaces all current database data and uploads with the backup contents."
    )
    return {
        "backup_id": backup_id,
        "backup": desc,
        "verification": verification,
        "current": {
            "app_version": app_version,
            "db_revision": current_revision,
            "maintenance_mode": maintenance_mode,
            "row_counts": current_counts,
        },
        "compatibility": {
            "backup_db_revision": backup_revision,
            "current_db_revision": current_revision,
            "revision_matches": revision_matches,
            "backup_app_version": manifest.get("app_version"),
            "current_app_version": app_version,
            "app_version_matches": manifest.get("app_version") == app_version,
        },
        "impact": {
            "backup_row_counts": manifest_counts,
            "current_row_counts": current_counts,
        },
        "can_restore": bool(verification["verified"] and revision_matches and maintenance_mode),
        "requires": {
            "maintenance_mode": True,
            "confirmation_phrase": f"RESTORE {backup_id}",
        },
        "warnings": warnings,
    }


def enqueue_backup_restore(
    db: OrmSession,
    *,
    backup_id: str,
    backup_dir: str,
    created_by: int | None,
    request_id: str | None = None,
) -> Any:
    """Enqueue a destructive restore job (one active restore at a time)."""
    payload: dict[str, Any] = {"backup_id": backup_id, "backup_dir": backup_dir}
    if request_id:
        payload["request_id"] = request_id
    return enqueue_job(
        db,
        kind=BACKUP_RESTORE_KIND,
        payload=payload,
        scope_key=BACKUP_RESTORE_SCOPE,
        idempotency_key=None,
        priority=10,
        max_attempts=1,
        created_by=created_by,
    )


def active_restore_job(db: OrmSession) -> Any | None:
    from libreschedule.models import Job

    return db.scalar(
        select(Job)
        .where(
            Job.kind == BACKUP_RESTORE_KIND,
            Job.status.in_(["queued", "running"]),
        )
        .order_by(Job.id.desc())
        .limit(1)
    )
