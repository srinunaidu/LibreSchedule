# SPDX-License-Identifier: Apache-2.0
"""Import engine (B12): storage, parsing, validation, dry-run, commit, templates."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.jobs import JobContext, enqueue_job, register_builtin_handlers
from libreschedule.errors import ProblemError
from libreschedule.models import (
    ImportBatch,
    ImportRow,
    ImportStatus,
    JobRole,
    Setting,
    Site,
    Skill,
    Team,
)

ALLOWED_EXTS = {".csv", ".xlsx"}
IMPORT_KINDS_VALIDATE = "import.validate"
IMPORT_KINDS_DRY_RUN = "import.dry_run"
IMPORT_KINDS_COMMIT = "import.commit"
IMPORT_KINDS_PURGE = "import.purge_uploads"

# Foundation §8 template columns (* required). Order matters.
TEMPLATES: dict[str, list[str]] = {
    "sites": ["site_code*", "name*", "timezone*", "address"],
    "teams": ["team_code*", "name*", "site_code*"],
    "job_roles": ["role_code*", "name*"],
    "skills": ["skill_code*", "name*"],
    "shift_blocks": ["block_code*", "name*", "site_code*", "start_time*", "end_time*"],
    "shift_templates": [
        "template_code*",
        "name*",
        "site_code*",
        "block_code*",
        "start_time*",
        "end_time*",
        "break_minutes*",
        "required_skill_code",
    ],
    "shift_patterns": ["pattern_code*", "name*", "site_code*", "team_code", "cycle_weeks*"],
    "pattern_slots": ["pattern_code*", "week_index*", "weekday*", "template_code"],
    "employees": [
        "employee_number*",
        "first_name*",
        "last_name*",
        "email",
        "site_code*",
        "team_code*",
        "role_code*",
        "employment_status",
        "contracted_hours_per_week*",
        "max_hours_per_week",
        "seniority_date",
        "create_ess_account",
    ],
    "employee_skills": ["employee_number*", "skill_code*", "level"],
    "pattern_assignments": ["employee_number*", "pattern_code*", "effective_from*", "effective_to"],
    "availability": ["employee_number*", "weekday*", "kind*", "start_time", "end_time"],
    "time_off": ["employee_number*", "type_code*", "start_date*", "end_date*", "partial_day"],
    "demand_history": ["date*", "team_code*", "role_code*", "block_code*", "required_headcount*"],
    "attendance": ["employee_number*", "date*", "status*", "hours_worked"],
    "users": ["email*", "role_code*", "employee_number", "display_name"],
}

# columns that are always rejected if present (no payroll)
PAYROLL_TOKENS = ("pay", "salary", "wage", "rate", "tax", "bonus")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _data_dir() -> Path:
    return Path(get_settings().data_dir)


def upload_dir() -> Path:
    p = _data_dir() / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe_ext(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise ProblemError(
            status=400,
            code="unsupported_file_type",
            detail="Only .csv and .xlsx files are supported.",
        )
    return ext


def store_upload(*, filename: str, content: bytes) -> tuple[str, str, int]:
    ext = _safe_ext(filename)
    max_bytes = get_settings().upload_max_mb * 1024 * 1024
    size = len(content)
    if size > max_bytes:
        raise ProblemError(
            status=413,
            code="file_too_large",
            detail=f"File exceeds {get_settings().upload_max_mb} MB limit.",
        )
    if size == 0:
        raise ProblemError(status=400, code="empty_file", detail="Uploaded file is empty.")
    sha = hashlib.sha256(content).hexdigest()
    prefix = sha[:2]
    dest_dir = upload_dir() / prefix
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{sha}{ext}"
    # store bytes (idempotent by sha)
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(dest)
    stored_path = str(dest.relative_to(_data_dir()))
    return stored_path, sha, size


def resolve_stored_path(stored_path: str) -> Path:
    # stored_path is relative to data_dir (e.g. uploads/ab/<sha>.csv)
    p = (_data_dir() / stored_path).resolve()
    base = _data_dir().resolve()
    if not str(p).startswith(str(base)):
        raise ProblemError(status=400, code="invalid_path", detail="Invalid stored path.")
    return p


def template_columns(import_type: str) -> list[str]:
    cols = TEMPLATES.get(import_type)
    if cols is None:
        raise ProblemError(
            status=404, code="not_found", detail=f"Unknown import type: {import_type}"
        )
    return cols


def required_columns(import_type: str) -> list[str]:
    return [c[:-1] for c in template_columns(import_type) if c.endswith("*")]


def optional_columns(import_type: str) -> list[str]:
    return [c for c in template_columns(import_type) if not c.endswith("*")]


def all_columns(import_type: str) -> list[str]:
    return [c[:-1] if c.endswith("*") else c for c in template_columns(import_type)]


def normalize_header(name: str) -> str:
    # BOM-safe, trim, lower, spaces/hyphens -> underscore
    n = name.replace("\ufeff", "").strip().lower()
    n = re.sub(r"[\s\-]+", "_", n)
    n = re.sub(r"[^a-z0-9_]", "", n)
    return n


def _check_payroll_headers(headers: list[str]) -> None:
    for h in headers:
        nh = normalize_header(h)
        for tok in PAYROLL_TOKENS:
            if tok in nh:
                raise ProblemError(
                    status=400,
                    code="payroll_columns_not_supported",
                    detail=f"Column '{h}' is not supported (no payroll/rate/tax fields).",
                )


def parse_file(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    ext = path.suffix.lower()
    if ext == ".csv":
        return _parse_csv(path)
    if ext == ".xlsx":
        return _parse_xlsx(path)
    raise ProblemError(status=400, code="unsupported_file_type", detail="Unsupported file type.")


def _parse_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    # UTF-8 BOM tolerant, streaming-ish (read rows; files capped at 50MB)
    text = path.read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ProblemError(status=400, code="missing_header", detail="CSV file has no header row.")
    headers = [h for h in reader.fieldnames if h is not None]
    if not any(h.strip() for h in headers):
        raise ProblemError(status=400, code="missing_header", detail="CSV header row is empty.")
    rows: list[dict[str, str]] = []
    for raw in reader:
        # normalize None keys/values
        row = {str(k): ("" if v is None else str(v)) for k, v in raw.items() if k is not None}
        # skip fully empty rows
        if all((v or "").strip() == "" for v in row.values()):
            continue
        rows.append(row)
    if not rows:
        # contract: malformed/empty/missing-header files return error
        # Treat no data rows as empty.
        raise ProblemError(status=400, code="empty_file", detail="File contains no data rows.")
    _check_payroll_headers(headers)
    return headers, rows


def _parse_xlsx(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration:
            raise ProblemError(
                status=400, code="missing_header", detail="XLSX file is empty."
            ) from None
        headers = ["" if v is None else str(v) for v in header_row]
        if not any(h.strip() for h in headers):
            raise ProblemError(
                status=400, code="missing_header", detail="XLSX header row is empty."
            )
        rows: list[dict[str, str]] = []
        for values in rows_iter:
            vals = list(values)
            if all(v is None or str(v).strip() == "" for v in vals):
                continue
            row: dict[str, str] = {}
            for i, h in enumerate(headers):
                if not h.strip():
                    continue
                v = vals[i] if i < len(vals) else None
                row[h] = "" if v is None else str(v)
            if row and not all((v or "").strip() == "" for v in row.values()):
                rows.append(row)
        if not rows:
            raise ProblemError(status=400, code="empty_file", detail="File contains no data rows.")
        _check_payroll_headers(headers)
        return headers, rows
    finally:
        wb.close()


def suggest_mapping(headers: list[str], import_type: str) -> dict[str, str]:
    """Auto-suggest mapping: target_field -> source_header."""
    target_cols = all_columns(import_type)
    norm_targets = {normalize_header(c): c for c in target_cols}
    mapping: dict[str, str] = {}
    for h in headers:
        nh = normalize_header(h)
        if nh in norm_targets and norm_targets[nh] not in mapping:
            mapping[norm_targets[nh]] = h
    return mapping


def _get_saved_mapping(db: OrmSession, import_type: str) -> dict[str, str] | None:
    row = db.get(Setting, "import_mappings")
    if row is None or not isinstance(row.value, dict):
        return None
    m = row.value.get(import_type)
    if isinstance(m, dict):
        return {str(k): str(v) for k, v in m.items()}
    return None


def save_mapping(
    db: OrmSession, *, import_type: str, mapping: dict[str, str], actor_user_id: int | None
) -> None:
    row = db.get(Setting, "import_mappings")
    now = utcnow()
    value: dict[str, Any] = {}
    if row is not None and isinstance(row.value, dict):
        value = dict(row.value)
    value[import_type] = mapping
    if row is None:
        db.add(
            Setting(key="import_mappings", value=value, updated_by=actor_user_id, updated_at=now)
        )
    else:
        row.value = value
        row.updated_by = actor_user_id
        row.updated_at = now
    db.flush()


@dataclass
class ParsedRow:
    row_number: int
    raw: dict[str, str]
    normalized: dict[str, Any]
    errors: list[dict[str, str]]
    warnings: list[dict[str, str]]
    action: str  # create|update|skip|error


def _row_error(column: str | None, code: str, message: str) -> dict[str, str]:
    return {"column": column or "", "code": code, "message": message}


def _is_blank(v: Any) -> bool:
    return v is None or str(v).strip() == ""


def _norm_str(v: Any) -> str | None:
    if _is_blank(v):
        return None
    return str(v).strip()


def _norm_bool(v: Any) -> bool | None:
    if _is_blank(v):
        return None
    s = str(v).strip().lower()
    if s in {"true", "1", "yes", "y"}:
        return True
    if s in {"false", "0", "no", "n"}:
        return False
    return None


def _norm_int(v: Any) -> int | None:
    if _is_blank(v):
        return None
    try:
        return int(str(v).strip())
    except Exception:
        return None


def _norm_float(v: Any) -> float | None:
    if _is_blank(v):
        return None
    try:
        return float(str(v).strip())
    except Exception:
        return None


def validate_and_normalize_rows(
    db: OrmSession,
    *,
    import_type: str,
    headers: list[str],
    rows: list[dict[str, str]],
    mapping: dict[str, str],
    check_cancel: Callable[[], None] | None = None,
) -> list[ParsedRow]:
    required = required_columns(import_type)
    all_cols = all_columns(import_type)
    # mapping completeness: required target columns must be mapped to an existing header
    header_set = set(headers)
    missing = [c for c in required if c not in mapping or mapping[c] not in header_set]
    if missing:
        raise ProblemError(
            status=400,
            code="missing_required_mapping",
            detail=f"Missing required column mapping: {', '.join(missing)}",
            errors=[{"field": c, "message": "required mapping missing"} for c in missing],
        )

    # unknown mapped source columns warn? contract: "Unknown columns warn+ignore"
    # Unknown headers (not mapped to known target) are warned at batch level.
    parsed: list[ParsedRow] = []
    seen_keys: dict[str, int] = {}

    for idx, raw in enumerate(rows, start=2):  # header is row 1
        if check_cancel and (idx % 200 == 0):
            check_cancel()
        normalized: dict[str, Any] = {}
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        for col in all_cols:
            src = mapping.get(col)
            normalized[col] = raw.get(src, "") if src else ""
        # required values
        for col in required:
            if _is_blank(normalized.get(col)):
                errors.append(_row_error(col, "missing_required", f"{col} is required"))
        # type-specific light validation / normalization
        _validate_type_fields(import_type, normalized, errors, warnings)
        # duplicate natural key within file
        nk = _natural_key(import_type, normalized)
        if nk is not None:
            if nk in seen_keys:
                errors.append(
                    _row_error(None, "dup_key", f"Duplicate key '{nk}' also at row {seen_keys[nk]}")
                )
            else:
                seen_keys[nk] = idx
        action = "error" if errors else "create"
        parsed.append(
            ParsedRow(
                row_number=idx,
                raw=raw,
                normalized=normalized,
                errors=errors,
                warnings=warnings,
                action=action,
            )
        )
    return parsed


def _natural_key(import_type: str, n: dict[str, Any]) -> str | None:
    def g(k: str) -> str:
        return str(n.get(k) or "").strip().lower()

    if import_type == "sites":
        return f"site:{g('site_code')}" if g("site_code") else None
    if import_type == "teams":
        return f"team:{g('site_code')}:{g('team_code')}" if g("team_code") else None
    if import_type == "job_roles":
        return f"job_role:{g('role_code')}" if g("role_code") else None
    if import_type == "skills":
        return f"skill:{g('skill_code')}" if g("skill_code") else None
    if import_type == "shift_blocks":
        return f"block:{g('site_code')}:{g('block_code')}" if g("block_code") else None
    if import_type == "employees":
        return f"employee:{g('employee_number')}" if g("employee_number") else None
    if import_type == "users":
        return f"user:{g('email')}" if g("email") else None
    # generic fallback: no within-file dup enforcement
    return None


def _validate_type_fields(
    import_type: str,
    n: dict[str, Any],
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> None:
    # Minimal structural validation; deeper FK checks happen at commit/dry-run where useful.
    if import_type == "employees":
        ch = _norm_float(n.get("contracted_hours_per_week"))
        mh = _norm_float(n.get("max_hours_per_week"))
        if n.get("contracted_hours_per_week") and ch is None:
            errors.append(_row_error("contracted_hours_per_week", "bad_number", "Must be a number"))
        if n.get("max_hours_per_week") and mh is None:
            errors.append(_row_error("max_hours_per_week", "bad_number", "Must be a number"))
        if ch is not None and mh is not None and mh < ch:
            errors.append(
                _row_error(
                    "max_hours_per_week",
                    "contract_violation",
                    "max_hours_per_week must be >= contracted_hours_per_week",
                )
            )
        status = _norm_str(n.get("employment_status"))
        if status and status.lower() not in {"active", "leave", "inactive", "terminated"}:
            errors.append(_row_error("employment_status", "bad_enum", "Invalid employment_status"))
        if n.get("seniority_date") and not _is_iso_date(n.get("seniority_date")):
            errors.append(_row_error("seniority_date", "bad_date", "Expected YYYY-MM-DD"))
        if n.get("create_ess_account") and _norm_bool(n.get("create_ess_account")) is None:
            errors.append(_row_error("create_ess_account", "bad_bool", "Expected true/false"))
    if import_type == "teams":
        pass
    if import_type in {"availability"}:
        kind = _norm_str(n.get("kind"))
        if kind and kind.lower() not in {"available", "unavailable"}:
            errors.append(_row_error("kind", "bad_enum", "kind must be available|unavailable"))
        wd = _norm_str(n.get("weekday"))
        if wd and wd.lower()[:3] not in {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}:
            errors.append(_row_error("weekday", "bad_enum", "Invalid weekday"))
    if import_type == "time_off":
        for col in ("start_date", "end_date"):
            if n.get(col) and not _is_iso_date(n.get(col)):
                errors.append(_row_error(col, "bad_date", "Expected YYYY-MM-DD"))
        if (
            _is_iso_date(n.get("start_date"))
            and _is_iso_date(n.get("end_date"))
            and str(n.get("start_date")) > str(n.get("end_date"))
        ):
            errors.append(
                _row_error("end_date", "contract_violation", "end_date must be >= start_date")
            )
        pd = _norm_str(n.get("partial_day"))
        if pd and pd.lower() not in {"full", "am", "pm"}:
            errors.append(_row_error("partial_day", "bad_enum", "Invalid partial_day"))
    if import_type == "demand_history":
        if n.get("date") and not _is_iso_date(n.get("date")):
            errors.append(_row_error("date", "bad_date", "Expected YYYY-MM-DD"))
        rh = _norm_int(n.get("required_headcount"))
        if n.get("required_headcount") and rh is None:
            errors.append(_row_error("required_headcount", "bad_number", "Must be an integer"))
    if import_type == "holidays":
        pass


def _is_iso_date(v: Any) -> bool:
    if _is_blank(v):
        return False
    s = str(v).strip()
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except Exception:
        return False


def _batch_or_404(db: OrmSession, batch_id: int) -> ImportBatch:
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise ProblemError(status=404, code="not_found", detail="Import batch not found.")
    return b


def _ensure_type_selected(batch: ImportBatch) -> str:
    if not batch.type:
        raise ProblemError(
            status=400, code="type_required", detail="Import type must be selected first."
        )
    return str(batch.type)


def _assert_not_users_for_analyst(*, role_code: str, import_type: str | None) -> None:
    if role_code == "analyst" and import_type == "users":
        raise ProblemError(status=403, code="forbidden", detail="Analyst cannot import users.")


def create_batch(
    db: OrmSession,
    *,
    filename: str,
    content: bytes,
    created_by: int | None,
    import_type: str | None = None,
) -> ImportBatch:
    stored_path, sha, size = store_upload(filename=filename, content=content)
    now = utcnow()
    batch = ImportBatch(
        type=import_type,
        status=ImportStatus.UPLOADED.value,
        filename=filename,
        stored_path=stored_path,
        sha256=sha,
        size_bytes=size,
        created_by=created_by,
        created_at=now,
        updated_at=now,
    )
    db.add(batch)
    db.flush()
    return batch


def find_committed_duplicate(
    db: OrmSession, *, import_type: str, sha256: str
) -> ImportBatch | None:
    return db.scalar(
        select(ImportBatch)
        .where(
            ImportBatch.type == import_type,
            ImportBatch.sha256 == sha256,
            ImportBatch.status == ImportStatus.COMMITTED.value,
        )
        .order_by(ImportBatch.committed_at.desc())
        .limit(1)
    )


def set_batch_type(
    db: OrmSession, *, batch: ImportBatch, import_type: str, actor_user_id: int | None
) -> ImportBatch:
    if import_type not in TEMPLATES:
        raise ProblemError(
            status=400, code="invalid_type", detail=f"Unsupported import type: {import_type}"
        )
    if batch.status in {ImportStatus.COMMITTING.value, ImportStatus.COMMITTED.value}:
        raise ProblemError(
            status=409, code="invalid_transition", detail="Cannot change type after commit started."
        )
    batch.type = import_type
    # prefill mapping from saved mapping or auto-suggest
    headers, _ = parse_file(resolve_stored_path(batch.stored_path))
    saved = _get_saved_mapping(db, import_type)
    mapping = suggest_mapping(headers, import_type)
    if saved:
        # keep saved where header exists
        for k, v in saved.items():
            if v in headers:
                mapping[k] = v
    batch.mapping = {"columns": mapping, "headers": headers}
    batch.updated_at = utcnow()
    db.flush()
    return batch


def set_batch_mapping(
    db: OrmSession, *, batch: ImportBatch, mapping: dict[str, str], actor_user_id: int | None
) -> ImportBatch:
    import_type = _ensure_type_selected(batch)
    headers, _ = parse_file(resolve_stored_path(batch.stored_path))
    # only keep known targets
    allowed = set(all_columns(import_type))
    clean = {k: v for k, v in mapping.items() if k in allowed and v in headers}
    batch.mapping = {"columns": clean, "headers": headers}
    save_mapping(db, import_type=import_type, mapping=clean, actor_user_id=actor_user_id)
    batch.updated_at = utcnow()
    db.flush()
    return batch


def _clear_rows(db: OrmSession, batch_id: int) -> None:
    db.execute(delete(ImportRow).where(ImportRow.batch_id == batch_id))
    db.flush()


def _stage_rows(
    db: OrmSession,
    *,
    batch: ImportBatch,
    parsed: list[ParsedRow],
    check_cancel: Callable[[], None] | None = None,
) -> None:
    now = utcnow()
    for i, r in enumerate(parsed, start=1):
        if check_cancel and (i % 500 == 0):
            check_cancel()
        status = "error" if r.errors else ("warning" if r.warnings else "valid")
        errs = r.errors + ([{**w, "severity": "warning"} for w in r.warnings] if r.warnings else [])
        db.add(
            ImportRow(
                batch_id=batch.id,
                row_number=r.row_number,
                raw=r.raw,
                normalized=r.normalized,
                status=status,
                action=r.action if status != "error" else "error",
                errors=errs or None,
            )
        )
    batch.row_count = len(parsed)
    batch.error_count = sum(1 for r in parsed if r.errors)
    batch.warning_count = sum(1 for r in parsed if (not r.errors and r.warnings))
    batch.valid_count = batch.row_count - batch.error_count
    batch.updated_at = now
    db.flush()


def _load_mapping(batch: ImportBatch) -> dict[str, str]:
    m = batch.mapping or {}
    cols = m.get("columns") if isinstance(m, dict) else None
    if not isinstance(cols, dict):
        return {}
    return {str(k): str(v) for k, v in cols.items()}


def run_validate(
    db: OrmSession,
    *,
    batch: ImportBatch,
    check_cancel: Callable[[], None] | None = None,
) -> dict[str, Any]:
    import_type = _ensure_type_selected(batch)
    headers, rows = parse_file(resolve_stored_path(batch.stored_path))
    mapping = _load_mapping(batch)
    if not mapping:
        mapping = suggest_mapping(headers, import_type)
        batch.mapping = {"columns": mapping, "headers": headers}
    if check_cancel:
        check_cancel()
    parsed = validate_and_normalize_rows(
        db,
        import_type=import_type,
        headers=headers,
        rows=rows,
        mapping=mapping,
        check_cancel=check_cancel,
    )
    _clear_rows(db, batch.id)
    _stage_rows(db, batch=batch, parsed=parsed, check_cancel=check_cancel)
    unknown = [
        h
        for h in headers
        if normalize_header(h) not in {normalize_header(c) for c in all_columns(import_type)}
    ]
    batch.status = ImportStatus.VALIDATED.value
    batch.validated_at = utcnow()
    batch.result = {
        **(batch.result or {}),
        "validate": {
            "row_count": batch.row_count,
            "valid_count": batch.valid_count,
            "error_count": batch.error_count,
            "warning_count": batch.warning_count,
            "unknown_columns": unknown,
        },
    }
    batch.updated_at = utcnow()
    db.flush()
    out = batch.result["validate"]
    assert isinstance(out, dict)
    return out


def _ensure_validated(batch: ImportBatch) -> None:
    if batch.status not in {
        ImportStatus.VALIDATED.value,
        ImportStatus.DRY_RUN_READY.value,
        ImportStatus.COMMITTED.value,
        ImportStatus.FAILED.value,
    }:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Batch must be validated before dry-run/commit.",
        )
    if batch.validated_at is None:
        raise ProblemError(
            status=409,
            code="invalid_transition",
            detail="Batch must be validated before dry-run/commit.",
        )


def _adapter_for(import_type: str) -> ImportAdapter | None:
    return ADAPTERS.get(import_type)


def run_dry_run(
    db: OrmSession,
    *,
    batch: ImportBatch,
    check_cancel: Callable[[], None] | None = None,
) -> dict[str, Any]:
    import_type = _ensure_type_selected(batch)
    _ensure_validated(batch)
    adapter = _adapter_for(import_type)
    rows = list(
        db.scalars(
            select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_number)
        )
    )
    preview: list[dict[str, Any]] = []
    counts = {"create": 0, "update": 0, "skip": 0, "error": 0}
    for i, r in enumerate(rows, start=1):
        if check_cancel and (i % 200 == 0):
            check_cancel()
        if r.status == "error":
            action = "error"
            diff = None
        elif adapter is None:
            action = "error"
            r.status = "error"
            r.action = "error"
            r.errors = (r.errors or []) + [
                _row_error(
                    None, "unsupported_type", f"No adapter registered for {import_type} in B12"
                )
            ]
            diff = None
        else:
            action, diff, err = adapter.dry_run_row(db, r.normalized or {})
            if err:
                r.status = "error"
                r.action = "error"
                r.errors = (r.errors or []) + [err]
                action = "error"
            else:
                r.action = action
        counts[action] = counts.get(action, 0) + 1
        if len(preview) < 50:
            preview.append(
                {"row_number": r.row_number, "action": action, "diff": diff, "errors": r.errors}
            )
    batch.error_count = sum(1 for r in rows if r.status == "error")
    batch.valid_count = sum(1 for r in rows if r.status != "error")
    batch.status = ImportStatus.DRY_RUN_READY.value
    batch.dry_run_at = utcnow()
    batch.result = {**(batch.result or {}), "dry_run": {"counts": counts, "preview": preview}}
    batch.updated_at = utcnow()
    db.flush()
    out = batch.result["dry_run"]
    assert isinstance(out, dict)
    return out


class ImportAdapter:
    import_type: str
    key_fields: tuple[str, ...] = ()

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        raise NotImplementedError

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None]:
        raise NotImplementedError


class _SimpleCodeNameAdapter(ImportAdapter):
    def __init__(
        self,
        import_type: str,
        model: type[Any],
        code_field: str,
        name_field: str,
        extra_fields: tuple[str, ...] = (),
    ):  # noqa: ANN401
        self.import_type = import_type
        self.model = model
        self.code_field = code_field
        self.name_field = name_field
        self.extra_fields = extra_fields
        self.key_fields = (code_field,)

    def _code(self, n: dict[str, Any]) -> str:
        return str(n.get(self.code_field) or "").strip()

    def _name(self, n: dict[str, Any]) -> str:
        return str(n.get(self.name_field) or "").strip()

    def _extra(self, n: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in self.extra_fields:
            if f in n and not _is_blank(n.get(f)):
                out[f] = str(n.get(f)).strip()
        return out

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        code = self._code(normalized)
        name = self._name(normalized)
        if not code or not name:
            return (
                "error",
                None,
                _row_error(self.code_field, "missing_required", "Missing required key/name"),
            )
        existing = db.scalar(select(self.model).where(self.model.code == code))
        if existing is None:
            return "create", {"code": code, "name": name}, None
        changes: dict[str, Any] = {}
        if existing.name != name:
            changes["name"] = {"from": existing.name, "to": name}
        for k, v in self._extra(normalized).items():
            if hasattr(existing, k) and getattr(existing, k) != v:
                changes[k] = {"from": getattr(existing, k), "to": v}
        if changes:
            return "update", {"code": code, "changes": changes}, None
        return "skip", {"code": code}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None]:
        code = self._code(normalized)
        name = self._name(normalized)
        existing = db.scalar(select(self.model).where(self.model.code == code))
        extra = self._extra(normalized)
        if existing is None:
            obj = self.model(
                code=code, name=name, **{k: v for k, v in extra.items() if hasattr(self.model, k)}
            )
            db.add(obj)
            db.flush()
            return "create", {"code": code}
        changed = False
        if existing.name != name:
            existing.name = name
            changed = True
        for k, v in extra.items():
            if hasattr(existing, k) and getattr(existing, k) != v:
                setattr(existing, k, v)
                changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"code": code}
        return "skip", {"code": code}


class SitesAdapter(_SimpleCodeNameAdapter):
    def __init__(self) -> None:
        super().__init__("sites", Site, "site_code", "name", extra_fields=("timezone", "address"))

    def _extra(self, n: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        tz = _norm_str(n.get("timezone"))
        addr = _norm_str(n.get("address"))
        if tz:
            out["timezone"] = tz
        if addr is not None:
            out["address"] = addr
        return out

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        tz = _norm_str(normalized.get("timezone"))
        if not tz:
            return "error", None, _row_error("timezone", "missing_required", "timezone is required")
        return super().dry_run_row(db, normalized)

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None]:
        tz = _norm_str(normalized.get("timezone"))
        if not tz:
            raise ValueError("timezone is required")
        return super().apply_row(db, normalized)


class TeamsAdapter(ImportAdapter):
    import_type = "teams"
    key_fields = ("team_code", "site_code")

    def _resolve(
        self, db: OrmSession, n: dict[str, Any]
    ) -> tuple[str, str, Site | None, dict[str, str] | None]:
        code = str(n.get("team_code") or "").strip()
        name = str(n.get("name") or "").strip()
        site_code = str(n.get("site_code") or "").strip()
        if not code or not name or not site_code:
            missing = "team_code" if not code else ("name" if not name else "site_code")
            return (
                code,
                name,
                None,
                _row_error(missing, "missing_required", f"{missing} is required"),
            )
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return (
                code,
                name,
                None,
                _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'"),
            )
        return code, name, site, None

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        code, name, site, err = self._resolve(db, normalized)
        if err or site is None:
            return "error", None, err
        existing = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == code))
        if existing is None:
            return "create", {"team_code": code, "site_code": site.code}, None
        if existing.name != name:
            return (
                "update",
                {"team_code": code, "changes": {"name": {"from": existing.name, "to": name}}},
                None,
            )
        return "skip", {"team_code": code}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None]:
        code, name, site, err = self._resolve(db, normalized)
        if err or site is None:
            raise ValueError(err["message"] if err else "invalid row")
        existing = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == code))
        if existing is None:
            db.add(Team(site_id=site.id, code=code, name=name))
            db.flush()
            return "create", {"team_code": code}
        if existing.name != name:
            existing.name = name
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"team_code": code}
        return "skip", {"team_code": code}


class JobRolesAdapter(_SimpleCodeNameAdapter):
    def __init__(self) -> None:
        super().__init__("job_roles", JobRole, "role_code", "name")


class SkillsAdapter(_SimpleCodeNameAdapter):
    def __init__(self) -> None:
        super().__init__("skills", Skill, "skill_code", "name")


ADAPTERS: dict[str, ImportAdapter] = {
    "sites": SitesAdapter(),
    "teams": TeamsAdapter(),
    "job_roles": JobRolesAdapter(),
    "skills": SkillsAdapter(),
}


def run_commit(
    db: OrmSession,
    *,
    batch: ImportBatch,
    allow_partial: bool,
    check_cancel: Callable[[], None] | None = None,
) -> dict[str, Any]:
    import_type = _ensure_type_selected(batch)
    # re-committing same committed batch is a no-op
    if batch.status == ImportStatus.COMMITTED.value:
        return {"noop": True, "status": batch.status, "result": batch.result}
    _ensure_validated(batch)
    adapter = _adapter_for(import_type)
    if adapter is None:
        batch.status = ImportStatus.FAILED.value
        batch.result = {
            **(batch.result or {}),
            "commit": {"ok": False, "error": f"No adapter registered for {import_type} (B13)."},
        }
        batch.updated_at = utcnow()
        db.flush()
        raise ProblemError(
            status=409,
            code="unsupported_type",
            detail=f"Commit not supported for {import_type}: no adapter registered (B13).",
        )

    # re-verify file sha256
    p = resolve_stored_path(batch.stored_path)
    actual = hashlib.sha256(p.read_bytes()).hexdigest()
    if actual != batch.sha256:
        batch.status = ImportStatus.FAILED.value
        batch.result = {**(batch.result or {}), "commit": {"ok": False, "error": "sha256_mismatch"}}
        batch.updated_at = utcnow()
        db.flush()
        raise ProblemError(
            status=409,
            code="sha256_mismatch",
            detail="Stored file sha256 mismatch; re-upload required.",
        )

    rows = list(
        db.scalars(
            select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_number)
        )
    )
    # ensure dry-run/validation decisions exist
    # if any error rows and not allow_partial -> block
    error_rows = [r for r in rows if r.status == "error"]
    if error_rows and not allow_partial:
        batch.status = ImportStatus.FAILED.value
        batch.result = {
            **(batch.result or {}),
            "commit": {"ok": False, "error": "row_errors", "error_count": len(error_rows)},
        }
        batch.updated_at = utcnow()
        db.flush()
        raise ProblemError(
            status=409, code="row_errors", detail="Batch has row errors; fix or use allow_partial."
        )

    if check_cancel:
        check_cancel()
    batch.status = ImportStatus.COMMITTING.value
    batch.options = {**(batch.options or {}), "allow_partial": bool(allow_partial)}
    batch.updated_at = utcnow()
    db.flush()

    counts = {"create": 0, "update": 0, "skip": 0, "error": 0, "committed": 0, "skipped": 0}

    def _apply_all() -> None:
        for i, r in enumerate(rows, start=1):
            if check_cancel and (i % 200 == 0):
                check_cancel()
            if r.status == "error":
                if allow_partial:
                    r.status = "skipped"
                    r.action = "skip"
                    counts["skipped"] += 1
                    counts["skip"] += 1
                    continue
                raise ValueError(f"row {r.row_number} has errors")
            try:
                action, _diff = adapter.apply_row(db, r.normalized or {})
                r.status = "committed"
                r.action = action
                counts[action] = counts.get(action, 0) + 1
                counts["committed"] += 1
            except Exception as exc:
                if allow_partial:
                    r.status = "skipped"
                    r.action = "error"
                    r.errors = (r.errors or []) + [_row_error(None, "commit_error", str(exc)[:300])]
                    counts["skipped"] += 1
                    counts["error"] += 1
                    continue
                raise
        # injected mid-commit failure for tests
        if (batch.options or {}).get("inject_fail_mid_commit"):
            raise RuntimeError("injected mid-commit failure")

    try:
        if allow_partial:
            # partial: commit valid rows; per-row errors skip. Still in one transaction.
            _apply_all()
            db.flush()
        else:
            # atomic: rollback all target changes on any failure
            with db.begin_nested():
                _apply_all()
                db.flush()
    except Exception as exc:
        # atomic failure: rollback handled by savepoint; mark batch failed
        db.flush()
        batch.status = ImportStatus.FAILED.value
        batch.result = {
            **(batch.result or {}),
            "commit": {"ok": False, "error": str(exc)[:500], "counts": counts},
        }
        batch.updated_at = utcnow()
        # mark rows not committed as skipped/error? keep statuses as-is for report
        db.flush()
        out = batch.result["commit"]
        assert isinstance(out, dict)
        return out

    batch.status = ImportStatus.COMMITTED.value
    batch.committed_at = utcnow()
    batch.error_count = sum(1 for r in rows if r.status == "error")
    batch.result = {
        **(batch.result or {}),
        "commit": {"ok": True, "counts": counts, "allow_partial": allow_partial},
    }
    batch.updated_at = utcnow()
    db.flush()
    out2 = batch.result["commit"]
    assert isinstance(out2, dict)
    return out2


def get_batch_summary(batch: ImportBatch) -> dict[str, Any]:
    return {
        "id": batch.id,
        "type": batch.type,
        "status": batch.status,
        "filename": batch.filename,
        "sha256": batch.sha256,
        "size_bytes": batch.size_bytes,
        "row_count": batch.row_count,
        "valid_count": batch.valid_count,
        "error_count": batch.error_count,
        "warning_count": batch.warning_count,
        "result": batch.result,
        "created_at": batch.created_at,
        "validated_at": batch.validated_at,
        "dry_run_at": batch.dry_run_at,
        "committed_at": batch.committed_at,
    }


def _load_batch_for_job(db: OrmSession, job_payload: dict[str, Any]) -> ImportBatch:
    batch_id = int(job_payload.get("batch_id") or 0)
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise ValueError(f"import batch {batch_id} not found")
    return batch


def handle_import_validate(ctx: JobContext, job: Any) -> dict[str, Any]:
    batch = _load_batch_for_job(ctx.db, job.payload or {})
    ctx.check_cancel()
    ctx.set_progress(5, "parsing file")
    # re-validate clears stale staged preview
    _clear_rows(ctx.db, batch.id)
    batch.status = ImportStatus.UPLOADED.value
    ctx.db.flush()
    ctx.set_progress(20, "validating rows")
    result = run_validate(ctx.db, batch=batch, check_cancel=ctx.check_cancel)
    ctx.check_cancel()
    ctx.set_progress(100, "validated")
    return {"batch_id": batch.id, "stage": "validate", **result}


def handle_import_dry_run(ctx: JobContext, job: Any) -> dict[str, Any]:
    batch = _load_batch_for_job(ctx.db, job.payload or {})
    ctx.check_cancel()
    ctx.set_progress(10, "dry-run")
    result = run_dry_run(ctx.db, batch=batch, check_cancel=ctx.check_cancel)
    ctx.check_cancel()
    ctx.set_progress(100, "dry-run complete")
    return {"batch_id": batch.id, "stage": "dry_run", **result}


def handle_import_commit(ctx: JobContext, job: Any) -> dict[str, Any]:
    batch = _load_batch_for_job(ctx.db, job.payload or {})
    ctx.check_cancel()
    allow_partial = bool(
        (job.payload or {}).get("allow_partial") or (batch.options or {}).get("allow_partial")
    )
    ctx.set_progress(10, "committing")
    result = run_commit(
        ctx.db, batch=batch, allow_partial=allow_partial, check_cancel=ctx.check_cancel
    )
    ctx.check_cancel()
    ctx.set_progress(100, "commit complete")
    return {"batch_id": batch.id, "stage": "commit", **result}


def handle_import_purge_uploads(ctx: JobContext, job: Any) -> dict[str, Any]:
    """Delete raw upload files for batches completed > UPLOAD_RETENTION_DAYS."""
    settings = get_settings()
    days = int(settings.upload_retention_days)
    cutoff = utcnow() - __import__("datetime").timedelta(days=days)
    # completed = committed/failed/cancelled and older than cutoff
    q = select(ImportBatch).where(
        ImportBatch.status.in_(
            [ImportStatus.COMMITTED.value, ImportStatus.FAILED.value, ImportStatus.CANCELLED.value]
        ),
        ImportBatch.updated_at < cutoff,
    )
    batches = list(ctx.db.scalars(q))
    deleted = 0
    for b in batches:
        p = resolve_stored_path(b.stored_path)
        if p.exists():
            try:
                p.unlink()
                deleted += 1
            except Exception:
                pass
        # keep metadata; mark path as purged
        if not p.exists() and not b.stored_path.endswith("#purged"):
            b.stored_path = b.stored_path + "#purged"
            b.updated_at = utcnow()
    ctx.set_progress(100, "purge complete")
    ctx.db.flush()
    return {"deleted_files": deleted, "batches_considered": len(batches)}


def register_import_handlers() -> None:
    from libreschedule.core.jobs import is_registered_kind, register_handler

    for kind, handler in [
        (IMPORT_KINDS_VALIDATE, handle_import_validate),
        (IMPORT_KINDS_DRY_RUN, handle_import_dry_run),
        (IMPORT_KINDS_COMMIT, handle_import_commit),
        (IMPORT_KINDS_PURGE, handle_import_purge_uploads),
    ]:
        if not is_registered_kind(kind):
            register_handler(kind, handler)


def enqueue_import_job(
    db: OrmSession,
    *,
    kind: str,
    batch: ImportBatch,
    created_by: int | None,
    payload_extra: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> Any:
    register_builtin_handlers()
    register_import_handlers()
    payload = {"batch_id": batch.id}
    if payload_extra:
        payload.update(payload_extra)
    job = enqueue_job(
        db,
        kind=kind,
        payload=payload,
        scope_key=f"import:{batch.id}",
        idempotency_key=idempotency_key,
        created_by=created_by,
    )
    if kind == IMPORT_KINDS_VALIDATE:
        batch.validate_job_id = job.id
    elif kind == IMPORT_KINDS_DRY_RUN:
        batch.dry_run_job_id = job.id
    elif kind == IMPORT_KINDS_COMMIT:
        batch.commit_job_id = job.id
    batch.updated_at = utcnow()
    db.flush()
    return job


def enqueue_daily_import_purge(db: OrmSession, *, now: datetime | None = None) -> Any:
    """Enqueue once-per-day import upload purge (idempotent)."""
    register_builtin_handlers()
    register_import_handlers()
    now = now or utcnow()
    day = now.strftime("%Y-%m-%d")
    scope = f"import.purge:{day}"
    return enqueue_job(
        db,
        kind=IMPORT_KINDS_PURGE,
        payload={"trigger": "daily"},
        scope_key=scope,
        idempotency_key=scope,
        created_by=None,
    )


def build_error_csv(db: OrmSession, *, batch_id: int) -> str:
    rows = list(
        db.scalars(
            select(ImportRow)
            .where(ImportRow.batch_id == batch_id, ImportRow.status == "error")
            .order_by(ImportRow.row_number)
        )
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["row_number", "column", "code", "message"])
    for r in rows:
        errs = r.errors or []
        if not errs:
            w.writerow([r.row_number, "", "error", "row error"])
            continue
        for e in errs:
            if isinstance(e, dict):
                w.writerow(
                    [r.row_number, e.get("column", ""), e.get("code", ""), e.get("message", "")]
                )
    return buf.getvalue()
