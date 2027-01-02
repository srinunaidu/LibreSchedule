# SPDX-License-Identifier: Apache-2.0
"""Import engine (B12): storage, parsing, validation, dry-run, commit, templates."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import JobContext, enqueue_job, register_builtin_handlers
from libreschedule.core.security import generate_token, hash_password
from libreschedule.errors import ProblemError
from libreschedule.models import (
    AvailabilityRule,
    DemandHistory,
    DemandTemplate,
    DemandTemplateRow,
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    Holiday,
    ImportBatch,
    ImportRow,
    ImportStatus,
    JobRole,
    PartialDay,
    PatternAssignment,
    Role,
    RuleKind,
    Setting,
    ShiftBlock,
    ShiftPattern,
    ShiftPatternSlot,
    ShiftTemplate,
    Site,
    Skill,
    Team,
    TimeOffDay,
    TimeOffRequest,
    TimeOffStatus,
    TimeOffType,
    TokenKind,
    User,
)
from libreschedule.services.auth import issue_user_token

ResolveResult = tuple[Any, dict[str, Any] | None]
RowResult = tuple[str, dict[str, Any] | None, dict[str, Any] | None]
ApplyResult = tuple[str, dict[str, Any]]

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
    "holidays": ["site_code*", "date*", "name*"],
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
    "demand_template": [
        "template_name*",
        "site_code*",
        "team_code*",
        "day_of_week*",
        "role_code*",
        "block_code*",
        "interval_start_minutes",
        "required_headcount*",
    ],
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


def _imports_dir() -> Path:
    p = _data_dir() / "imports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def invite_csv_path(batch_id: int) -> Path:
    p = _imports_dir() / "invites"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"batch-{batch_id}-invites.csv"


def invite_csv_downloaded_marker(batch_id: int) -> Path:
    return invite_csv_path(batch_id).with_suffix(".downloaded")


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
    if import_type == "shift_templates":
        return (
            f"shift_template:{g('site_code')}:{g('template_code')}" if g("template_code") else None
        )
    if import_type == "shift_patterns":
        return f"shift_pattern:{g('site_code')}:{g('pattern_code')}" if g("pattern_code") else None
    if import_type == "pattern_slots":
        if g("pattern_code") and g("week_index") and g("weekday"):
            return f"pattern_slot:{g('pattern_code')}:{g('week_index')}:{g('weekday')}"
        return None
    if import_type == "employees":
        return f"employee:{g('employee_number')}" if g("employee_number") else None
    if import_type == "employee_skills":
        if g("employee_number") and g("skill_code"):
            return f"employee_skill:{g('employee_number')}:{g('skill_code')}"
        return None
    if import_type == "pattern_assignments":
        if g("employee_number") and g("pattern_code") and g("effective_from"):
            return (
                f"pattern_assignment:{g('employee_number')}:"
                f"{g('pattern_code')}:{g('effective_from')}"
            )
        return None
    if import_type == "availability":
        if g("employee_number") and g("weekday") and g("kind"):
            return (
                f"availability:{g('employee_number')}:{g('weekday')}:{g('kind')}:"
                f"{g('start_time')}:{g('end_time')}"
            )
        return None
    if import_type == "time_off":
        if g("employee_number") and g("type_code") and g("start_date") and g("end_date"):
            pd = g('partial_day') or 'full'
            return (
                f"time_off:{g('employee_number')}:{g('type_code')}:"
                f"{g('start_date')}:{g('end_date')}:{pd}"
            )
        return None
    if import_type == "holidays" and g("site_code") and g("date"):
        return f"holiday:{g('site_code')}:{g('date')}"
    if import_type == "demand_history":
        if g("team_code") and g("role_code") and g("block_code") and g("date"):
            return f"demand_history:{g('team_code')}:{g('role_code')}:{g('block_code')}:{g('date')}"
        return None
    if import_type == "demand_template":
        if (
            g("template_name")
            and g("site_code")
            and g("team_code")
            and g("day_of_week")
            and g("role_code")
            and g("block_code")
        ):
            iv = g("interval_start_minutes") or "daily"
            return (
                f"demand_template:{g('site_code')}:{g('team_code')}:"
                f"{g('template_name')}:{g('day_of_week')}:{g('role_code')}:"
                f"{g('block_code')}:{iv}"
            )
        return None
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
        if rh is not None and (rh < 0 or rh > 1000):
            errors.append(
                _row_error(
                    "required_headcount",
                    "out_of_range",
                    "required_headcount must be between 0 and 1000",
                )
            )
    if import_type == "demand_template":
        dow = _norm_int(n.get("day_of_week"))
        if n.get("day_of_week") and dow is None:
            errors.append(
                _row_error("day_of_week", "bad_number", "Must be an integer 0-6")
            )
        if dow is not None and (dow < 0 or dow > 6):
            errors.append(
                _row_error(
                    "day_of_week", "out_of_range", "day_of_week must be 0-6 (Mon=0)"
                )
            )
        rh = _norm_int(n.get("required_headcount"))
        if n.get("required_headcount") and rh is None:
            errors.append(
                _row_error("required_headcount", "bad_number", "Must be an integer")
            )
        if rh is not None and (rh < 0 or rh > 1000):
            errors.append(
                _row_error(
                    "required_headcount",
                    "out_of_range",
                    "required_headcount must be between 0 and 1000",
                )
            )
        iv = n.get("interval_start_minutes")
        if not _is_blank(iv):
            ivn = _norm_int(iv)
            if ivn is None:
                errors.append(
                    _row_error(
                        "interval_start_minutes",
                        "bad_number",
                        "Must be an integer minute offset",
                    )
                )
            elif ivn < 0 or ivn >= 1440 or ivn % 30 != 0:
                errors.append(
                    _row_error(
                        "interval_start_minutes",
                        "out_of_range",
                        "interval_start_minutes must be 0..1410 in 30-min steps",
                    )
                )
    if import_type == "shift_blocks":
        for col in ("start_time", "end_time"):
            if n.get(col) and _parse_time(n.get(col), col)[1]:
                errors.append(_row_error(col, "bad_time", "Expected HH:MM"))
    if import_type == "shift_templates":
        for col in ("start_time", "end_time"):
            if n.get(col) and _parse_time(n.get(col), col)[1]:
                errors.append(_row_error(col, "bad_time", "Expected HH:MM"))
        if n.get("break_minutes") and _norm_int(n.get("break_minutes")) is None:
            errors.append(_row_error("break_minutes", "bad_number", "Must be an integer"))
    if import_type == "shift_patterns":
        cw = _norm_int(n.get("cycle_weeks"))
        if n.get("cycle_weeks") and cw is None:
            errors.append(_row_error("cycle_weeks", "bad_number", "Must be an integer"))
        if cw is not None and (cw < 1 or cw > 8):
            errors.append(
                _row_error("cycle_weeks", "contract_violation", "cycle_weeks must be 1-8")
            )
    if import_type == "pattern_slots":
        wi = _norm_int(n.get("week_index"))
        if n.get("week_index") and wi is None:
            errors.append(_row_error("week_index", "bad_number", "Must be an integer"))
        _, werr = _parse_weekday(n.get("weekday"), "weekday")
        if n.get("weekday") and werr:
            errors.append(werr)
    if import_type == "employee_skills" and n.get("level") and _norm_int(n.get("level")) is None:
        errors.append(_row_error("level", "bad_number", "Must be an integer"))
    if import_type == "pattern_assignments":
        for col in ("effective_from", "effective_to"):
            if n.get(col) and not _is_iso_date(n.get(col)):
                errors.append(_row_error(col, "bad_date", "Expected YYYY-MM-DD"))
        if (
            _is_iso_date(n.get("effective_from"))
            and _is_iso_date(n.get("effective_to"))
            and str(n.get("effective_to")) < str(n.get("effective_from"))
        ):
            errors.append(
                _row_error(
                    "effective_to", "contract_violation", "effective_to must be >= effective_from"
                )
            )
    if import_type == "users":
        # email required already handled; role validated at resolve
        pass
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


def _assert_import_admin(*, role_code: str, import_type: str | None = None) -> None:
    if role_code != "admin":
        raise ProblemError(status=403, code="forbidden", detail="Imports are restricted to Admin.")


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


@dataclass
class CommitContext:
    actor_user_id: int | None = None
    deactivate_missing: bool = False
    seen_keys: set[str] = None  # type: ignore[assignment]
    invites: list[dict[str, str]] = None  # type: ignore[assignment]
    provisioned_user_ids: list[int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.seen_keys is None:
            self.seen_keys = set()
        if self.invites is None:
            self.invites = []
        if self.provisioned_user_ids is None:
            self.provisioned_user_ids = []


def _parse_date(v: Any, field: str) -> tuple[date | None, dict[str, str] | None]:
    if _is_blank(v):
        return None, None
    s = str(v).strip()
    try:
        return datetime.strptime(s, "%Y-%m-%d").date(), None
    except Exception:
        return None, _row_error(field, "bad_date", "Expected YYYY-MM-DD")


def _parse_time(v: Any, field: str) -> tuple[time | None, dict[str, str] | None]:
    if _is_blank(v):
        return None, None
    s = str(v).strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).time(), None
        except Exception:
            pass
    return None, _row_error(field, "bad_time", "Expected HH:MM")


WEEKDAY_MAP = {
    "mon": 1,
    "monday": 1,
    "tue": 2,
    "tues": 2,
    "tuesday": 2,
    "wed": 3,
    "wednesday": 3,
    "thu": 4,
    "thur": 4,
    "thurs": 4,
    "thursday": 4,
    "fri": 5,
    "friday": 5,
    "sat": 6,
    "saturday": 6,
    "sun": 7,
    "sunday": 7,
}
WEEKDAY_NAMES = {1: "mon", 2: "tue", 3: "wed", 4: "thu", 5: "fri", 6: "sat", 7: "sun"}


def _parse_weekday(v: Any, field: str) -> tuple[int | None, dict[str, str] | None]:
    if _is_blank(v):
        return None, None
    s = str(v).strip().lower()
    if s in WEEKDAY_MAP:
        return WEEKDAY_MAP[s], None
    if s.isdigit() and 1 <= int(s) <= 7:
        return int(s), None
    return None, _row_error(field, "bad_enum", "Invalid weekday")


def _compute_duration(
    start_t: time, end_t: time, break_minutes: int
) -> tuple[int, bool, dict[str, str] | None]:
    sm = start_t.hour * 60 + start_t.minute
    em = end_t.hour * 60 + end_t.minute
    if em > sm:
        span = em - sm
        crosses = False
    else:
        span = (24 * 60 - sm) + em
        crosses = True
    if span <= 0 or span > 1440:
        return 0, crosses, _row_error("duration_minutes", "invalid_duration", "Invalid shift span")
    if break_minutes < 0 or break_minutes >= span:
        return (
            0,
            crosses,
            _row_error(
                "break_minutes", "contract_violation", "break_minutes must be >= 0 and < shift span"
            ),
        )
    dur = span - break_minutes
    if dur <= 0 or dur > 1440:
        return 0, crosses, _row_error("duration_minutes", "invalid_duration", "Invalid duration")
    return dur, crosses, None


def _norm_email(v: Any) -> str | None:
    s = _norm_str(v)
    return s.lower() if s else None


def _is_true(v: Any) -> bool:
    b = _norm_bool(v)
    return b is True


class ImportAdapter:
    import_type: str
    key_fields: tuple[str, ...] = ()
    supports_deactivate_missing: bool = False

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        raise NotImplementedError

    def apply_row(
        self,
        db: OrmSession,
        normalized: dict[str, Any],
        *,
        context: CommitContext | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        raise NotImplementedError

    def collect_seen_key(self, normalized: dict[str, Any]) -> str | None:
        return _natural_key(self.import_type, normalized)

    def deactivate_missing(self, db: OrmSession, *, seen_keys: set[str]) -> int:
        raise ProblemError(
            status=400,
            code="deactivate_missing_unsupported",
            detail=f"deactivate_missing is not supported for {self.import_type}.",
        )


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
        self,
        db: OrmSession,
        normalized: dict[str, Any],
        *,
        context: CommitContext | None = None,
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
        self,
        db: OrmSession,
        normalized: dict[str, Any],
        *,
        context: CommitContext | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        tz = _norm_str(normalized.get("timezone"))
        if not tz:
            raise ValueError("timezone is required")
        return super().apply_row(db, normalized, context=context)


class TeamsAdapter(ImportAdapter):
    import_type = "teams"
    key_fields = ("team_code", "site_code")
    supports_deactivate_missing = True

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

    def _seen(self, n: dict[str, Any]) -> str | None:
        site_code = str(n.get("site_code") or "").strip().lower()
        code = str(n.get("team_code") or "").strip().lower()
        return f"team:{site_code}:{code}" if site_code and code else None

    def collect_seen_key(self, normalized: dict[str, Any]) -> str | None:
        return self._seen(normalized)

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None, dict[str, str] | None]:
        code, name, site, err = self._resolve(db, normalized)
        if err or site is None:
            return "error", None, err
        existing = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == code))
        if existing is None:
            return "create", {"team_code": code, "site_code": site.code}, None
        changes: dict[str, Any] = {}
        if existing.name != name:
            changes["name"] = {"from": existing.name, "to": name}
        if existing.archived_at is not None:
            changes["archived_at"] = {"from": "archived", "to": None}
        if changes:
            return "update", {"team_code": code, "changes": changes}, None
        return "skip", {"team_code": code}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> tuple[str, dict[str, Any] | None]:
        code, name, site, err = self._resolve(db, normalized)
        if err or site is None:
            raise ValueError(err["message"] if err else "invalid row")
        existing = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == code))
        if existing is None:
            db.add(Team(site_id=site.id, code=code, name=name))
            db.flush()
            return "create", {"team_code": code}
        changed = False
        if existing.name != name:
            existing.name = name
            changed = True
        if existing.archived_at is not None:
            existing.archived_at = None
            changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"team_code": code}
        return "skip", {"team_code": code}

    def deactivate_missing(self, db: OrmSession, *, seen_keys: set[str]) -> int:
        teams = list(db.scalars(select(Team).where(Team.archived_at.is_(None))))
        n = 0
        for t in teams:
            site = db.get(Site, t.site_id)
            key = f"team:{(site.code if site else '').lower()}:{t.code.lower()}"
            if key not in seen_keys:
                t.archived_at = utcnow()
                t.updated_at = utcnow()
                n += 1
        if n:
            db.flush()
        return n


class JobRolesAdapter(_SimpleCodeNameAdapter):
    def __init__(self) -> None:
        super().__init__("job_roles", JobRole, "role_code", "name")


class SkillsAdapter(_SimpleCodeNameAdapter):
    def __init__(self) -> None:
        super().__init__("skills", Skill, "skill_code", "name")


class ShiftBlocksAdapter(ImportAdapter):
    import_type = "shift_blocks"
    key_fields = ("site_code", "block_code")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        site_code = str(n.get("site_code") or "").strip()
        code = str(n.get("block_code") or "").strip()
        name = str(n.get("name") or "").strip()
        if not site_code or not code or not name:
            missing = "site_code" if not site_code else ("block_code" if not code else "name")
            return None, _row_error(missing, "missing_required", f"{missing} is required")
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        st, err = _parse_time(n.get("start_time"), "start_time")
        et, err2 = _parse_time(n.get("end_time"), "end_time")
        err = err or err2
        if not _is_blank(n.get("start_time")) and st is None and err is None:
            err = _row_error("start_time", "bad_time", "Expected HH:MM")
        if not _is_blank(n.get("end_time")) and et is None and err is None:
            err = _row_error("end_time", "bad_time", "Expected HH:MM")
        if st is None:
            err = err or _row_error("start_time", "missing_required", "start_time is required")
        if et is None:
            err = err or _row_error("end_time", "missing_required", "end_time is required")
        if err:
            return None, err
        return {
            "site": site,
            "code": code,
            "name": name,
            "window_start": st,
            "window_end": et,
        }, None

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(
            select(ShiftBlock).where(
                ShiftBlock.site_id == r["site"].id, ShiftBlock.code == r["code"]
            )
        )
        if existing is None:
            return "create", {"block_code": r["code"]}, None
        changes = {}
        for f in ("name", "window_start", "window_end"):
            if getattr(existing, f) != r[f]:
                changes[f] = {"from": str(getattr(existing, f)), "to": str(r[f])}
        return (
            ("update", {"block_code": r["code"], "changes": changes}, None)
            if changes
            else ("skip", {"block_code": r["code"]}, None)
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.scalar(
            select(ShiftBlock).where(
                ShiftBlock.site_id == r["site"].id, ShiftBlock.code == r["code"]
            )
        )
        if existing is None:
            db.add(
                ShiftBlock(
                    site_id=r["site"].id,
                    code=r["code"],
                    name=r["name"],
                    window_start=r["window_start"],
                    window_end=r["window_end"],
                )
            )
            db.flush()
            return "create", {"block_code": r["code"]}
        changed = False
        for f in ("name", "window_start", "window_end"):
            if getattr(existing, f) != r[f]:
                setattr(existing, f, r[f])
                changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"block_code": r["code"]}
        return "skip", {"block_code": r["code"]}


class ShiftTemplatesAdapter(ImportAdapter):
    import_type = "shift_templates"
    key_fields = ("site_code", "template_code")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        site_code = str(n.get("site_code") or "").strip()
        code = str(n.get("template_code") or "").strip()
        name = str(n.get("name") or "").strip()
        block_code = str(n.get("block_code") or "").strip()
        if not site_code or not code or not name or not block_code:
            for k in ("site_code", "template_code", "name", "block_code"):
                if not str(n.get(k) or "").strip():
                    return None, _row_error(k, "missing_required", f"{k} is required")
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        block = db.scalar(
            select(ShiftBlock).where(ShiftBlock.site_id == site.id, ShiftBlock.code == block_code)
        )
        if block is None:
            return None, _row_error(
                "block_code", "unknown_shift_block", f"Unknown block_code '{block_code}' for site"
            )
        st, e1 = _parse_time(n.get("start_time"), "start_time")
        et, e2 = _parse_time(n.get("end_time"), "end_time")
        err = e1 or e2
        if st is None:
            err = err or _row_error("start_time", "missing_required", "start_time is required")
        if et is None:
            err = err or _row_error("end_time", "missing_required", "end_time is required")
        bm = _norm_int(n.get("break_minutes"))
        if _is_blank(n.get("break_minutes")) or bm is None:
            err = err or _row_error(
                "break_minutes",
                "missing_required" if _is_blank(n.get("break_minutes")) else "bad_number",
                "break_minutes is required",
            )
        if err:
            return None, err
        assert st and et and bm is not None
        dur, crosses, derr = _compute_duration(st, et, bm)
        if derr:
            return None, derr
        skill = None
        skill_code = _norm_str(n.get("required_skill_code"))
        if skill_code:
            skill = db.scalar(select(Skill).where(Skill.code == skill_code))
            if skill is None:
                return None, _row_error(
                    "required_skill_code", "unknown_skill", f"Unknown skill_code '{skill_code}'"
                )
        return {
            "site": site,
            "code": code,
            "name": name,
            "block": block,
            "start_time": st,
            "end_time": et,
            "break_minutes": bm,
            "duration_minutes": dur,
            "crosses_midnight": crosses,
            "required_skill_id": skill.id if skill else None,
        }, None

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(
            select(ShiftTemplate).where(
                ShiftTemplate.site_id == r["site"].id, ShiftTemplate.code == r["code"]
            )
        )
        if existing is None:
            return "create", {"template_code": r["code"]}, None
        changes: dict[str, dict[str, Any]] = {}
        for f in (
            "name",
            "start_time",
            "end_time",
            "break_minutes",
            "duration_minutes",
            "crosses_midnight",
            "required_skill_id",
        ):
            if getattr(existing, f) != r[f]:
                changes[f] = {"from": str(getattr(existing, f)), "to": str(r[f])}
        if existing.shift_block_id != r["block"].id:
            changes["shift_block_id"] = {"from": existing.shift_block_id, "to": r["block"].id}
        return (
            ("update", {"template_code": r["code"], "changes": changes}, None)
            if changes
            else ("skip", {"template_code": r["code"]}, None)
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.scalar(
            select(ShiftTemplate).where(
                ShiftTemplate.site_id == r["site"].id, ShiftTemplate.code == r["code"]
            )
        )
        if existing is None:
            db.add(
                ShiftTemplate(
                    site_id=r["site"].id,
                    shift_block_id=r["block"].id,
                    code=r["code"],
                    name=r["name"],
                    start_time=r["start_time"],
                    end_time=r["end_time"],
                    duration_minutes=r["duration_minutes"],
                    break_minutes=r["break_minutes"],
                    crosses_midnight=r["crosses_midnight"],
                    required_skill_id=r["required_skill_id"],
                )
            )
            db.flush()
            return "create", {"template_code": r["code"]}
        changed = False
        if existing.shift_block_id != r["block"].id:
            existing.shift_block_id = r["block"].id
            changed = True
        for f in (
            "name",
            "start_time",
            "end_time",
            "break_minutes",
            "duration_minutes",
            "crosses_midnight",
            "required_skill_id",
        ):
            if getattr(existing, f) != r[f]:
                setattr(existing, f, r[f])
                changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"template_code": r["code"]}
        return "skip", {"template_code": r["code"]}


class ShiftPatternsAdapter(ImportAdapter):
    import_type = "shift_patterns"
    key_fields = ("site_code", "pattern_code")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        site_code = str(n.get("site_code") or "").strip()
        code = str(n.get("pattern_code") or "").strip()
        name = str(n.get("name") or "").strip()
        if not site_code or not code or not name:
            for k in ("site_code", "pattern_code", "name"):
                if not str(n.get(k) or "").strip():
                    return None, _row_error(k, "missing_required", f"{k} is required")
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        team = None
        team_code = _norm_str(n.get("team_code"))
        if team_code:
            team = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == team_code))
            if team is None:
                return None, _row_error(
                    "team_code", "unknown_team", f"Unknown team_code '{team_code}' for site"
                )
        cw = _norm_int(n.get("cycle_weeks"))
        if cw is None:
            return None, _row_error(
                "cycle_weeks",
                "bad_number" if not _is_blank(n.get("cycle_weeks")) else "missing_required",
                "cycle_weeks must be an integer 1-8",
            )
        if cw < 1 or cw > 8:
            return None, _row_error(
                "cycle_weeks", "contract_violation", "cycle_weeks must be between 1 and 8"
            )
        return {"site": site, "team": team, "code": code, "name": name, "cycle_weeks": cw}, None

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(
            select(ShiftPattern).where(
                ShiftPattern.site_id == r["site"].id, ShiftPattern.code == r["code"]
            )
        )
        if existing is None:
            return "create", {"pattern_code": r["code"]}, None
        changes = {}
        if existing.name != r["name"]:
            changes["name"] = {"from": existing.name, "to": r["name"]}
        if existing.cycle_weeks != r["cycle_weeks"]:
            changes["cycle_weeks"] = {"from": existing.cycle_weeks, "to": r["cycle_weeks"]}
        new_team_id = r["team"].id if r["team"] else None
        if existing.team_id != new_team_id:
            changes["team_id"] = {"from": existing.team_id, "to": new_team_id}
        return (
            ("update", {"pattern_code": r["code"], "changes": changes}, None)
            if changes
            else ("skip", {"pattern_code": r["code"]}, None)
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.scalar(
            select(ShiftPattern).where(
                ShiftPattern.site_id == r["site"].id, ShiftPattern.code == r["code"]
            )
        )
        team_id = r["team"].id if r["team"] else None
        if existing is None:
            # anchor_date default to today (required by model); import doesn't carry it
            db.add(
                ShiftPattern(
                    site_id=r["site"].id,
                    team_id=team_id,
                    code=r["code"],
                    name=r["name"],
                    cycle_weeks=r["cycle_weeks"],
                    anchor_date=date.today(),
                )
            )
            db.flush()
            return "create", {"pattern_code": r["code"]}
        changed = False
        if existing.name != r["name"]:
            existing.name = r["name"]
            changed = True
        if existing.cycle_weeks != r["cycle_weeks"]:
            existing.cycle_weeks = r["cycle_weeks"]
            changed = True
        if existing.team_id != team_id:
            existing.team_id = team_id
            changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"pattern_code": r["code"]}
        return "skip", {"pattern_code": r["code"]}


class PatternSlotsAdapter(ImportAdapter):
    import_type = "pattern_slots"
    key_fields = ("pattern_code", "week_index", "weekday")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        pattern_code = str(n.get("pattern_code") or "").strip()
        if not pattern_code:
            return None, _row_error("pattern_code", "missing_required", "pattern_code is required")
        pattern = db.scalar(select(ShiftPattern).where(ShiftPattern.code == pattern_code))
        if pattern is None:
            return None, _row_error(
                "pattern_code", "unknown_shift_pattern", f"Unknown pattern_code '{pattern_code}'"
            )
        wi = _norm_int(n.get("week_index"))
        if wi is None:
            return None, _row_error(
                "week_index",
                "bad_number" if not _is_blank(n.get("week_index")) else "missing_required",
                "week_index is required",
            )
        if wi < 0 or wi >= pattern.cycle_weeks:
            return None, _row_error(
                "week_index",
                "contract_violation",
                f"week_index must be 0..{pattern.cycle_weeks - 1}",
            )
        wd, werr = _parse_weekday(n.get("weekday"), "weekday")
        if werr or wd is None:
            return None, werr or _row_error("weekday", "missing_required", "weekday is required")
        template = None
        template_code = _norm_str(n.get("template_code"))
        if template_code:
            template = db.scalar(
                select(ShiftTemplate).where(
                    ShiftTemplate.site_id == pattern.site_id, ShiftTemplate.code == template_code
                )
            )
            if template is None:
                return None, _row_error(
                    "template_code",
                    "unknown_shift_template",
                    f"Unknown template_code '{template_code}' for pattern site",
                )
        return {"pattern": pattern, "week_index": wi, "weekday": wd, "template": template}, None

    def _key(self, r: dict[str, Any]) -> str:
        return f"{r['pattern'].code}:{r['week_index']}:{r['weekday']}"

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(
            select(ShiftPatternSlot).where(
                ShiftPatternSlot.pattern_id == r["pattern"].id,
                ShiftPatternSlot.week_index == r["week_index"],
                ShiftPatternSlot.weekday == r["weekday"],
            )
        )
        tid = r["template"].id if r["template"] else None
        if existing is None:
            return (
                "create",
                {"slot": self._key(r), "template": (r["template"].code if r["template"] else None)},
                None,
            )
        if existing.shift_template_id != tid:
            return (
                "update",
                {
                    "slot": self._key(r),
                    "changes": {
                        "shift_template_id": {"from": existing.shift_template_id, "to": tid}
                    },
                },
                None,
            )
        return "skip", {"slot": self._key(r)}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        tid = r["template"].id if r["template"] else None
        existing = db.scalar(
            select(ShiftPatternSlot).where(
                ShiftPatternSlot.pattern_id == r["pattern"].id,
                ShiftPatternSlot.week_index == r["week_index"],
                ShiftPatternSlot.weekday == r["weekday"],
            )
        )
        if existing is None:
            db.add(
                ShiftPatternSlot(
                    pattern_id=r["pattern"].id,
                    week_index=r["week_index"],
                    weekday=r["weekday"],
                    shift_template_id=tid,
                )
            )
            db.flush()
            return "create", {"slot": self._key(r)}
        if existing.shift_template_id != tid:
            existing.shift_template_id = tid
            db.flush()
            return "update", {"slot": self._key(r)}
        return "skip", {"slot": self._key(r)}


class HolidaysAdapter(ImportAdapter):
    import_type = "holidays"
    key_fields = ("site_code", "date")

    def _resolve(
        self, db: OrmSession, n: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
        site_code = str(n.get("site_code") or "").strip()
        date_s = str(n.get("date") or "").strip()
        name = str(n.get("name") or "").strip()
        if not site_code or not date_s or not name:
            missing = "site_code" if not site_code else ("date" if not date_s else "name")
            return None, _row_error(missing, "missing_required", f"{missing} is required")
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        if not _is_iso_date(date_s):
            return None, _row_error("date", "bad_date", "Expected YYYY-MM-DD")
        return {"site": site, "date": date.fromisoformat(date_s), "name": name}, None

    def collect_seen_key(self, normalized: dict[str, Any]) -> str | None:
        return _natural_key("holidays", normalized)

    def dry_run_row(
        self, db: OrmSession, normalized: dict[str, Any]
    ) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err or r is None:
            return "error", None, err
        existing = db.scalar(
            select(Holiday).where(Holiday.site_id == r["site"].id, Holiday.date == r["date"])
        )
        if existing is None:
            return "create", {"site_code": r["site"].code, "date": r["date"].isoformat()}, None
        if existing.name != r["name"]:
            return (
                "update",
                {
                    "site_code": r["site"].code,
                    "date": r["date"].isoformat(),
                    "changes": {"name": {"from": existing.name, "to": r["name"]}},
                },
                None,
            )
        return "skip", {"site_code": r["site"].code, "date": r["date"].isoformat()}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err or r is None:
            raise ValueError(err["message"] if err else "invalid row")
        existing = db.scalar(
            select(Holiday).where(Holiday.site_id == r["site"].id, Holiday.date == r["date"])
        )
        if existing is None:
            row = Holiday(site_id=r["site"].id, date=r["date"], name=r["name"])
            db.add(row)
            db.flush()
            return "create", {"id": row.id}
        if existing.name != r["name"]:
            existing.name = r["name"]
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"id": existing.id}
        return "skip", {"id": existing.id}


class EmployeesAdapter(ImportAdapter):
    import_type = "employees"
    key_fields = ("employee_number",)
    supports_deactivate_missing = True

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        emp_no = str(n.get("employee_number") or "").strip()
        first = str(n.get("first_name") or "").strip()
        last = str(n.get("last_name") or "").strip()
        site_code = str(n.get("site_code") or "").strip()
        team_code = str(n.get("team_code") or "").strip()
        role_code = str(n.get("role_code") or "").strip()
        if not emp_no or not first or not last or not site_code or not team_code or not role_code:
            for k in (
                "employee_number",
                "first_name",
                "last_name",
                "site_code",
                "team_code",
                "role_code",
            ):
                if not str(n.get(k) or "").strip():
                    return None, _row_error(k, "missing_required", f"{k} is required")
        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        team = db.scalar(select(Team).where(Team.site_id == site.id, Team.code == team_code))
        if team is None:
            return None, _row_error(
                "team_code", "unknown_team", f"Unknown team_code '{team_code}' for site"
            )
        role = db.scalar(select(JobRole).where(JobRole.code == role_code))
        if role is None:
            return None, _row_error("role_code", "unknown_role", f"Unknown role_code '{role_code}'")
        ch = _norm_float(n.get("contracted_hours_per_week"))
        mh = _norm_float(n.get("max_hours_per_week"))
        if ch is None:
            return None, _row_error(
                "contracted_hours_per_week",
                "bad_number"
                if not _is_blank(n.get("contracted_hours_per_week"))
                else "missing_required",
                "contracted_hours_per_week is required",
            )
        if mh is None:
            return None, _row_error(
                "max_hours_per_week",
                "bad_number" if not _is_blank(n.get("max_hours_per_week")) else "missing_required",
                "max_hours_per_week is required",
            )
        if not (ch > 0 and ch <= mh and mh <= 168):
            return None, _row_error(
                "max_hours_per_week",
                "contract_violation",
                "Hours must satisfy 0 < contracted <= max <= 168",
            )
        status_s = (_norm_str(n.get("employment_status")) or "active").lower()
        if status_s not in {"active", "leave", "inactive", "terminated"}:
            return None, _row_error("employment_status", "bad_enum", "Invalid employment_status")
        sd, sd_err = _parse_date(n.get("seniority_date"), "seniority_date")
        if sd_err:
            return None, sd_err
        email = _norm_email(n.get("email"))
        create_ess = _norm_bool(n.get("create_ess_account"))
        if not _is_blank(n.get("create_ess_account")) and create_ess is None:
            return None, _row_error("create_ess_account", "bad_bool", "Expected true/false")
        return {
            "employee_number": emp_no,
            "first_name": first,
            "last_name": last,
            "email": email,
            "site": site,
            "team": team,
            "job_role": role,
            "employment_status": EmploymentStatus(status_s),
            "contracted_hours_per_week": ch,
            "max_hours_per_week": mh,
            "seniority_date": sd,
            "create_ess_account": bool(create_ess),
        }, None

    def _diff(self, existing: Employee, r: dict[str, Any]) -> dict[str, Any]:
        changes = {}
        for f in ("first_name", "last_name", "email"):
            old = getattr(existing, f)
            new = r[f]
            if (old or None) != (new or None):
                changes[f] = {"from": old, "to": new}
        if existing.site_id != r["site"].id:
            changes["site_id"] = {"from": existing.site_id, "to": r["site"].id}
        if existing.team_id != r["team"].id:
            changes["team_id"] = {"from": existing.team_id, "to": r["team"].id}
        if existing.job_role_id != r["job_role"].id:
            changes["job_role_id"] = {"from": existing.job_role_id, "to": r["job_role"].id}
        if existing.employment_status != r["employment_status"]:
            changes["employment_status"] = {
                "from": existing.employment_status.value,
                "to": r["employment_status"].value,
            }
        if float(existing.contracted_hours_per_week) != float(r["contracted_hours_per_week"]):
            changes["contracted_hours_per_week"] = {
                "from": str(existing.contracted_hours_per_week),
                "to": str(r["contracted_hours_per_week"]),
            }
        if float(existing.max_hours_per_week) != float(r["max_hours_per_week"]):
            changes["max_hours_per_week"] = {
                "from": str(existing.max_hours_per_week),
                "to": str(r["max_hours_per_week"]),
            }
        if existing.seniority_date != r["seniority_date"]:
            changes["seniority_date"] = {
                "from": str(existing.seniority_date) if existing.seniority_date else None,
                "to": str(r["seniority_date"]) if r["seniority_date"] else None,
            }
        return changes

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(
            select(Employee).where(Employee.employee_number == r["employee_number"])
        )
        if existing is None:
            return "create", {"employee_number": r["employee_number"]}, None
        changes = self._diff(existing, r)
        # note provisioning in dry-run diff if would create
        if r["create_ess_account"] and r["email"]:
            linked = db.scalar(
                select(User).where(User.employee_id == existing.id, User.role_code == "ess")
            )
            by_email = db.scalar(select(User).where(User.email == r["email"]))
            if not linked and not by_email:
                changes["provision_ess"] = {"from": None, "to": "invite"}
        return (
            ("update", {"employee_number": r["employee_number"], "changes": changes}, None)
            if changes
            else ("skip", {"employee_number": r["employee_number"]}, None)
        )

    def _maybe_provision(
        self,
        db: OrmSession,
        *,
        employee: Employee,
        r: dict[str, Any],
        context: CommitContext | None,
    ) -> str | None:
        if not r["create_ess_account"] or not r["email"] or context is None:
            return None
        # existing linked ESS user
        linked = db.scalar(
            select(User).where(User.employee_id == employee.id, User.role_code == "ess")
        )
        if linked is not None:
            return "existing_linked_account"
        by_email = db.scalar(select(User).where(User.email == r["email"]))
        if by_email is not None:
            # link if same person? don't create second account
            if by_email.employee_id is None and by_email.role_code == "ess":
                by_email.employee_id = employee.id
                by_email.updated_at = utcnow()
                db.flush()
                return "linked_existing_user"
            return "email_already_has_account"
        # create ESS user
        user = User(
            email=r["email"],
            display_name=f"{r['first_name']} {r['last_name']}".strip(),
            role_code="ess",
            employee_id=employee.id,
            active=True,
            must_change_password=True,
            password_hash=hash_password(generate_token()),
        )
        db.add(user)
        db.flush()
        token = issue_user_token(db, user, TokenKind.INVITE, 24 * 7)
        context.invites.append(
            {
                "employee_number": r["employee_number"],
                "email": r["email"],
                "user_id": str(user.id),
                "token": token,
            }
        )
        context.provisioned_user_ids.append(user.id)
        # audit without token
        write_audit(
            db,
            action="user.invite",
            resource_type="user",
            resource_id=user.id,
            before=None,
            after={
                "email": r["email"],
                "employee_id": employee.id,
                "source": "import",
                "role": "ess",
            },
            actor_user_id=context.actor_user_id,
            actor_role=None,
            ip=None,
            user_agent=None,
            request_id=None,
        )
        write_audit(
            db,
            action="user.create",
            resource_type="user",
            resource_id=user.id,
            before=None,
            after={
                "email": r["email"],
                "employee_id": employee.id,
                "source": "import",
                "role": "ess",
            },
            actor_user_id=context.actor_user_id,
            actor_role=None,
            ip=None,
            user_agent=None,
            request_id=None,
        )
        return "invited"

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.scalar(
            select(Employee).where(Employee.employee_number == r["employee_number"])
        )
        if existing is None:
            emp = Employee(
                employee_number=r["employee_number"],
                first_name=r["first_name"],
                last_name=r["last_name"],
                email=r["email"],
                site_id=r["site"].id,
                team_id=r["team"].id,
                job_role_id=r["job_role"].id,
                employment_status=r["employment_status"],
                contracted_hours_per_week=r["contracted_hours_per_week"],
                max_hours_per_week=r["max_hours_per_week"],
                seniority_date=r["seniority_date"],
            )
            db.add(emp)
            db.flush()
            prov = self._maybe_provision(db, employee=emp, r=r, context=context)
            return "create", {"employee_number": r["employee_number"], "provisioning": prov}
        changes = self._diff(existing, r)
        for f in ("first_name", "last_name", "email", "seniority_date"):
            setattr(existing, f, r[f])
        existing.site_id = r["site"].id
        existing.team_id = r["team"].id
        existing.job_role_id = r["job_role"].id
        existing.employment_status = r["employment_status"]
        existing.contracted_hours_per_week = r["contracted_hours_per_week"]
        existing.max_hours_per_week = r["max_hours_per_week"]
        if changes:
            existing.updated_at = utcnow()
        db.flush()
        prov = self._maybe_provision(db, employee=existing, r=r, context=context)
        if prov in {"invited", "linked_existing_user"}:
            return "update", {"employee_number": r["employee_number"], "provisioning": prov}
        if changes:
            return "update", {"employee_number": r["employee_number"], "provisioning": prov}
        return "skip", {"employee_number": r["employee_number"], "provisioning": prov}

    def collect_seen_key(self, normalized: dict[str, Any]) -> str | None:
        v = str(normalized.get("employee_number") or "").strip().lower()
        return f"employee:{v}" if v else None

    def deactivate_missing(self, db: OrmSession, *, seen_keys: set[str]) -> int:
        emps = list(db.scalars(select(Employee).where(Employee.archived_at.is_(None))))
        n = 0
        for e in emps:
            key = f"employee:{e.employee_number.lower()}"
            if key not in seen_keys:
                e.archived_at = utcnow()
                e.employment_status = EmploymentStatus.INACTIVE
                e.updated_at = utcnow()
                n += 1
        if n:
            db.flush()
        return n


class EmployeeSkillsAdapter(ImportAdapter):
    import_type = "employee_skills"
    key_fields = ("employee_number", "skill_code")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        emp_no = str(n.get("employee_number") or "").strip()
        skill_code = str(n.get("skill_code") or "").strip()
        if not emp_no:
            return None, _row_error(
                "employee_number", "missing_required", "employee_number is required"
            )
        if not skill_code:
            return None, _row_error("skill_code", "missing_required", "skill_code is required")
        emp = db.scalar(select(Employee).where(Employee.employee_number == emp_no))
        if emp is None:
            return None, _row_error(
                "employee_number", "unknown_employee", f"Unknown employee_number '{emp_no}'"
            )
        skill = db.scalar(select(Skill).where(Skill.code == skill_code))
        if skill is None:
            return None, _row_error(
                "skill_code", "unknown_skill", f"Unknown skill_code '{skill_code}'"
            )
        level = _norm_int(n.get("level"))
        if not _is_blank(n.get("level")) and level is None:
            return None, _row_error("level", "bad_number", "level must be an integer")
        return {"employee": emp, "skill": skill, "level": level}, None

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.get(EmployeeSkill, (r["employee"].id, r["skill"].id))
        if existing is None:
            return (
                "create",
                {"employee_number": r["employee"].employee_number, "skill_code": r["skill"].code},
                None,
            )
        if existing.level != r["level"]:
            return (
                "update",
                {
                    "employee_number": r["employee"].employee_number,
                    "skill_code": r["skill"].code,
                    "changes": {"level": {"from": existing.level, "to": r["level"]}},
                },
                None,
            )
        return (
            "skip",
            {"employee_number": r["employee"].employee_number, "skill_code": r["skill"].code},
            None,
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.get(EmployeeSkill, (r["employee"].id, r["skill"].id))
        if existing is None:
            db.add(
                EmployeeSkill(
                    employee_id=r["employee"].id, skill_id=r["skill"].id, level=r["level"]
                )
            )
            db.flush()
            return "create", {"employee_number": r["employee"].employee_number}
        if existing.level != r["level"]:
            existing.level = r["level"]
            db.flush()
            return "update", {"employee_number": r["employee"].employee_number}
        return "skip", {"employee_number": r["employee"].employee_number}


class PatternAssignmentsAdapter(ImportAdapter):
    import_type = "pattern_assignments"
    key_fields = ("employee_number", "pattern_code", "effective_from")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        emp_no = str(n.get("employee_number") or "").strip()
        pat_code = str(n.get("pattern_code") or "").strip()
        if not emp_no:
            return None, _row_error(
                "employee_number", "missing_required", "employee_number is required"
            )
        if not pat_code:
            return None, _row_error("pattern_code", "missing_required", "pattern_code is required")
        emp = db.scalar(select(Employee).where(Employee.employee_number == emp_no))
        if emp is None:
            return None, _row_error(
                "employee_number", "unknown_employee", f"Unknown employee_number '{emp_no}'"
            )
        pat = db.scalar(select(ShiftPattern).where(ShiftPattern.code == pat_code))
        if pat is None:
            return None, _row_error(
                "pattern_code", "unknown_shift_pattern", f"Unknown pattern_code '{pat_code}'"
            )
        ef, e1 = _parse_date(n.get("effective_from"), "effective_from")
        et, e2 = _parse_date(n.get("effective_to"), "effective_to")
        err = e1 or e2
        if ef is None:
            err = err or _row_error(
                "effective_from", "missing_required", "effective_from is required"
            )
        if err:
            return None, err
        assert ef is not None
        if et is not None and et < ef:
            return None, _row_error(
                "effective_to", "contract_violation", "effective_to must be >= effective_from"
            )
        # overlap check against existing other rows
        q = select(PatternAssignment).where(PatternAssignment.employee_id == emp.id)
        for other in db.scalars(q):
            # same natural key is update/skip, not overlap
            if other.pattern_id == pat.id and other.effective_from == ef:
                continue
            o_start = other.effective_from
            o_end = other.effective_to
            n_start = ef
            n_end = et
            # overlap if ranges intersect (open end = infinite)
            o_end_cmp = o_end or date.max
            n_end_cmp = n_end or date.max
            if n_start <= o_end_cmp and o_start <= n_end_cmp:
                return None, _row_error(
                    None, "overlap", "Overlapping pattern assignment for employee"
                )
        return {"employee": emp, "pattern": pat, "effective_from": ef, "effective_to": et}, None

    def _find(self, db: OrmSession, r: dict[str, Any]) -> Any:
        return db.scalar(
            select(PatternAssignment).where(
                PatternAssignment.employee_id == r["employee"].id,
                PatternAssignment.pattern_id == r["pattern"].id,
                PatternAssignment.effective_from == r["effective_from"],
            )
        )

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = self._find(db, r)
        if existing is None:
            return (
                "create",
                {
                    "employee_number": r["employee"].employee_number,
                    "pattern_code": r["pattern"].code,
                },
                None,
            )
        if existing.effective_to != r["effective_to"]:
            return (
                "update",
                {
                    "employee_number": r["employee"].employee_number,
                    "changes": {
                        "effective_to": {
                            "from": str(existing.effective_to),
                            "to": str(r["effective_to"]),
                        }
                    },
                },
                None,
            )
        return "skip", {"employee_number": r["employee"].employee_number}, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = self._find(db, r)
        if existing is None:
            db.add(
                PatternAssignment(
                    employee_id=r["employee"].id,
                    pattern_id=r["pattern"].id,
                    effective_from=r["effective_from"],
                    effective_to=r["effective_to"],
                    created_by=(context.actor_user_id if context else None),
                )
            )
            db.flush()
            return "create", {"employee_number": r["employee"].employee_number}
        if existing.effective_to != r["effective_to"]:
            existing.effective_to = r["effective_to"]
            db.flush()
            return "update", {"employee_number": r["employee"].employee_number}
        return "skip", {"employee_number": r["employee"].employee_number}


class AvailabilityAdapter(ImportAdapter):
    import_type = "availability"
    key_fields = ("employee_number", "weekday", "kind", "start_time", "end_time")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        emp_no = str(n.get("employee_number") or "").strip()
        if not emp_no:
            return None, _row_error(
                "employee_number", "missing_required", "employee_number is required"
            )
        emp = db.scalar(select(Employee).where(Employee.employee_number == emp_no))
        if emp is None:
            return None, _row_error(
                "employee_number", "unknown_employee", f"Unknown employee_number '{emp_no}'"
            )
        wd, werr = _parse_weekday(n.get("weekday"), "weekday")
        if werr or wd is None:
            return None, werr or _row_error("weekday", "missing_required", "weekday is required")
        kind_s = (_norm_str(n.get("kind")) or "").lower()
        if kind_s not in {"available", "unavailable"}:
            return None, _row_error(
                "kind",
                "bad_enum" if kind_s else "missing_required",
                "kind must be available|unavailable",
            )
        st, e1 = _parse_time(n.get("start_time"), "start_time")
        et, e2 = _parse_time(n.get("end_time"), "end_time")
        err = e1 or e2
        if err:
            return None, err
        if (st is None) != (et is None):
            return None, _row_error(
                "start_time",
                "contract_violation",
                "start_time and end_time must both be set or both empty",
            )
        if st is not None and et is not None and st >= et:
            return None, _row_error(
                "end_time", "contract_violation", "end_time must be after start_time"
            )
        return {
            "employee": emp,
            "weekday": wd,
            "kind": RuleKind(kind_s),
            "start_time": st,
            "end_time": et,
        }, None

    def _find(self, db: OrmSession, r: dict[str, Any]) -> Any:
        q = select(AvailabilityRule).where(
            AvailabilityRule.employee_id == r["employee"].id,
            AvailabilityRule.weekday == r["weekday"],
            AvailabilityRule.kind == r["kind"],
        )
        if r["start_time"] is None:
            q = q.where(AvailabilityRule.start_time.is_(None), AvailabilityRule.end_time.is_(None))
        else:
            q = q.where(
                AvailabilityRule.start_time == r["start_time"],
                AvailabilityRule.end_time == r["end_time"],
            )
        return db.scalar(q)

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = self._find(db, r)
        if existing is None:
            return (
                "create",
                {
                    "employee_number": r["employee"].employee_number,
                    "weekday": r["weekday"],
                    "kind": r["kind"].value,
                },
                None,
            )
        return (
            "skip",
            {"employee_number": r["employee"].employee_number, "weekday": r["weekday"]},
            None,
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = self._find(db, r)
        if existing is None:
            db.add(
                AvailabilityRule(
                    employee_id=r["employee"].id,
                    weekday=r["weekday"],
                    kind=r["kind"],
                    start_time=r["start_time"],
                    end_time=r["end_time"],
                )
            )
            db.flush()
            return "create", {"employee_number": r["employee"].employee_number}
        return "skip", {"employee_number": r["employee"].employee_number}


class TimeOffAdapter(ImportAdapter):
    import_type = "time_off"
    key_fields = ("employee_number", "type_code", "start_date", "end_date", "partial_day")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        emp_no = str(n.get("employee_number") or "").strip()
        type_code = str(n.get("type_code") or "").strip()
        if not emp_no:
            return None, _row_error(
                "employee_number", "missing_required", "employee_number is required"
            )
        if not type_code:
            return None, _row_error("type_code", "missing_required", "type_code is required")
        emp = db.scalar(select(Employee).where(Employee.employee_number == emp_no))
        if emp is None:
            return None, _row_error(
                "employee_number", "unknown_employee", f"Unknown employee_number '{emp_no}'"
            )
        tot = db.scalar(select(TimeOffType).where(TimeOffType.code == type_code))
        if tot is None:
            return None, _row_error(
                "type_code", "unknown_time_off_type", f"Unknown time_off_type '{type_code}'"
            )
        sd, e1 = _parse_date(n.get("start_date"), "start_date")
        ed, e2 = _parse_date(n.get("end_date"), "end_date")
        err = e1 or e2
        if sd is None:
            err = err or _row_error("start_date", "missing_required", "start_date is required")
        if ed is None:
            err = err or _row_error("end_date", "missing_required", "end_date is required")
        if err:
            return None, err
        assert sd and ed
        if ed < sd:
            return None, _row_error(
                "end_date", "contract_violation", "end_date must be >= start_date"
            )
        pd_s = (_norm_str(n.get("partial_day")) or "full").lower()
        if pd_s not in {"full", "am", "pm"}:
            return None, _row_error("partial_day", "bad_enum", "Invalid partial_day")
        if pd_s != "full" and sd != ed:
            return None, _row_error(
                "partial_day", "contract_violation", "partial_day AM/PM requires single-day request"
            )
        return {
            "employee": emp,
            "type": tot,
            "start_date": sd,
            "end_date": ed,
            "partial_day": PartialDay(pd_s),
        }, None

    def _find(self, db: OrmSession, r: dict[str, Any]) -> Any:
        return db.scalar(
            select(TimeOffRequest).where(
                TimeOffRequest.employee_id == r["employee"].id,
                TimeOffRequest.type_id == r["type"].id,
                TimeOffRequest.start_date == r["start_date"],
                TimeOffRequest.end_date == r["end_date"],
                TimeOffRequest.partial_day == r["partial_day"],
            )
        )

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = self._find(db, r)
        if existing is None:
            return (
                "create",
                {
                    "employee_number": r["employee"].employee_number,
                    "start_date": str(r["start_date"]),
                },
                None,
            )
        return (
            "skip",
            {"employee_number": r["employee"].employee_number, "start_date": str(r["start_date"])},
            None,
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = self._find(db, r)
        if existing is not None:
            return "skip", {"employee_number": r["employee"].employee_number}
        req = TimeOffRequest(
            employee_id=r["employee"].id,
            type_id=r["type"].id,
            start_date=r["start_date"],
            end_date=r["end_date"],
            partial_day=r["partial_day"],
            status=TimeOffStatus.SUBMITTED,
        )
        db.add(req)
        db.flush()
        # create day rows (submitted) - approved unique index not triggered
        d = r["start_date"]
        while d <= r["end_date"]:
            db.add(
                TimeOffDay(
                    request_id=req.id,
                    employee_id=r["employee"].id,
                    date=d,
                    status=TimeOffStatus.SUBMITTED,
                )
            )
            d = d + timedelta(days=1)
        db.flush()
        return "create", {"employee_number": r["employee"].employee_number, "request_id": req.id}


class UsersAdapter(ImportAdapter):
    import_type = "users"
    key_fields = ("email",)

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        email = _norm_email(n.get("email"))
        role_code = str(n.get("role_code") or "").strip().lower()
        if not email:
            return None, _row_error("email", "missing_required", "email is required")
        if not role_code:
            return None, _row_error("role_code", "missing_required", "role_code is required")
        role = db.get(Role, role_code)
        if role is None:
            return None, _row_error("role_code", "bad_enum", f"Unknown role_code '{role_code}'")
        emp = None
        emp_no = _norm_str(n.get("employee_number"))
        if emp_no:
            emp = db.scalar(select(Employee).where(Employee.employee_number == emp_no))
            if emp is None:
                return None, _row_error(
                    "employee_number", "unknown_employee", f"Unknown employee_number '{emp_no}'"
                )
        display_name = _norm_str(n.get("display_name"))
        return {
            "email": email,
            "role_code": role_code,
            "employee": emp,
            "display_name": display_name,
        }, None

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = db.scalar(select(User).where(User.email == r["email"]))
        if existing is None:
            return "create", {"email": r["email"]}, None
        changes = {}
        if existing.role_code != r["role_code"]:
            changes["role_code"] = {"from": existing.role_code, "to": r["role_code"]}
        new_emp_id = r["employee"].id if r["employee"] else existing.employee_id
        if r["employee"] and existing.employee_id != new_emp_id:
            changes["employee_id"] = {"from": existing.employee_id, "to": new_emp_id}
        if r["display_name"] and existing.display_name != r["display_name"]:
            changes["display_name"] = {"from": existing.display_name, "to": r["display_name"]}
        return (
            ("update", {"email": r["email"], "changes": changes}, None)
            if changes
            else ("skip", {"email": r["email"]}, None)
        )

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = db.scalar(select(User).where(User.email == r["email"]))
        if existing is None:
            user = User(
                email=r["email"],
                display_name=r["display_name"],
                role_code=r["role_code"],
                employee_id=(r["employee"].id if r["employee"] else None),
                active=True,
                must_change_password=True,
                password_hash=hash_password(generate_token()),
            )
            db.add(user)
            db.flush()
            return "create", {"email": r["email"]}
        changed = False
        if existing.role_code != r["role_code"]:
            existing.role_code = r["role_code"]
            changed = True
        if r["employee"] and existing.employee_id != r["employee"].id:
            existing.employee_id = r["employee"].id
            changed = True
        if r["display_name"] and existing.display_name != r["display_name"]:
            existing.display_name = r["display_name"]
            changed = True
        if changed:
            existing.updated_at = utcnow()
            db.flush()
            return "update", {"email": r["email"]}
        return "skip", {"email": r["email"]}


class DemandHistoryAdapter(ImportAdapter):
    import_type = "demand_history"
    key_fields = ("team_code", "role_code", "block_code", "date")

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        team_code = str(n.get("team_code") or "").strip()
        role_code = str(n.get("role_code") or "").strip()
        block_code = str(n.get("block_code") or "").strip()
        date_s = n.get("date")
        if not team_code:
            return None, _row_error("team_code", "missing_required", "team_code is required")
        if not role_code:
            return None, _row_error("role_code", "missing_required", "role_code is required")
        if not block_code:
            return None, _row_error("block_code", "missing_required", "block_code is required")
        d, derr = _parse_date(date_s, "date")
        if derr:
            return None, derr
        assert d is not None
        rh = _norm_int(n.get("required_headcount"))
        if rh is None:
            return None, _row_error(
                "required_headcount",
                "bad_number" if not _is_blank(n.get("required_headcount")) else "missing_required",
                "required_headcount must be an integer 0-1000",
            )
        if rh < 0 or rh > 1000:
            return None, _row_error(
                "required_headcount",
                "out_of_range",
                "required_headcount must be between 0 and 1000",
            )

        teams = list(db.scalars(select(Team).where(Team.code == team_code)).all())
        if not teams:
            return None, _row_error("team_code", "unknown_team", f"Unknown team_code '{team_code}'")
        if len(teams) > 1:
            return None, _row_error(
                "team_code",
                "ambiguous_team_code",
                f"team_code '{team_code}' exists in multiple sites; use a unique team code",
            )
        team = teams[0]

        roles = list(db.scalars(select(JobRole).where(JobRole.code == role_code)).all())
        if not roles:
            return None, _row_error(
                "role_code", "unknown_job_role", f"Unknown role_code '{role_code}'"
            )
        role = roles[0]

        blocks = list(db.scalars(select(ShiftBlock).where(ShiftBlock.code == block_code)).all())
        if not blocks:
            return None, _row_error(
                "block_code", "unknown_shift_block", f"Unknown block_code '{block_code}'"
            )
        # Prefer same-site block; if multiple, require same-site disambiguation.
        same_site = [b for b in blocks if b.site_id == team.site_id]
        if len(same_site) == 1:
            block = same_site[0]
        elif len(blocks) == 1:
            block = blocks[0]
        else:
            return None, _row_error(
                "block_code",
                "ambiguous_shift_block",
                f"block_code '{block_code}' exists in multiple sites; cannot resolve uniquely",
            )

        if team.site_id != block.site_id:
            return None, _row_error(
                "block_code",
                "site_mismatch",
                "team and shift block must belong to the same site",
            )

        return {
            "team": team,
            "job_role": role,
            "shift_block": block,
            "date": d,
            "required_headcount": rh,
        }, None

    def _find(self, db: OrmSession, r: dict[str, Any]) -> DemandHistory | None:
        return db.scalar(
            select(DemandHistory).where(
                DemandHistory.team_id == r["team"].id,
                DemandHistory.job_role_id == r["job_role"].id,
                DemandHistory.shift_block_id == r["shift_block"].id,
                DemandHistory.date == r["date"],
            )
        )

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        existing = self._find(db, r)
        payload = {
            "team_code": r["team"].code,
            "role_code": r["job_role"].code,
            "block_code": r["shift_block"].code,
            "date": str(r["date"]),
            "required_headcount": r["required_headcount"],
        }
        if existing is None:
            return "create", payload, None
        if existing.required_headcount == r["required_headcount"] and existing.source == "import":
            return "skip", payload, None
        return "update", payload, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        existing = self._find(db, r)
        actor = context.actor_user_id if context is not None else None
        if existing is None:
            row = DemandHistory(
                team_id=r["team"].id,
                job_role_id=r["job_role"].id,
                shift_block_id=r["shift_block"].id,
                date=r["date"],
                required_headcount=r["required_headcount"],
                source="import",
                updated_by=actor,
                updated_at=utcnow(),
            )
            db.add(row)
            db.flush()
            return "create", {"id": row.id}
        if existing.required_headcount == r["required_headcount"] and existing.source == "import":
            return "skip", {"id": existing.id}
        existing.required_headcount = r["required_headcount"]
        existing.source = "import"
        existing.updated_by = actor
        existing.updated_at = utcnow()
        db.flush()
        return "update", {"id": existing.id}


class DemandTemplateAdapter(ImportAdapter):
    import_type = "demand_template"
    key_fields = (
        "site_code",
        "team_code",
        "template_name",
        "day_of_week",
        "role_code",
        "block_code",
        "interval_start_minutes",
    )

    def _resolve(self, db: OrmSession, n: dict[str, Any]) -> ResolveResult:
        template_name = str(n.get("template_name") or "").strip()
        site_code = str(n.get("site_code") or "").strip()
        team_code = str(n.get("team_code") or "").strip()
        role_code = str(n.get("role_code") or "").strip()
        block_code = str(n.get("block_code") or "").strip()
        if not template_name:
            return None, _row_error(
                "template_name", "missing_required", "template_name is required"
            )
        if not site_code:
            return None, _row_error("site_code", "missing_required", "site_code is required")
        if not team_code:
            return None, _row_error("team_code", "missing_required", "team_code is required")
        if not role_code:
            return None, _row_error("role_code", "missing_required", "role_code is required")
        if not block_code:
            return None, _row_error("block_code", "missing_required", "block_code is required")
        dow = _norm_int(n.get("day_of_week"))
        if dow is None or dow < 0 or dow > 6:
            return None, _row_error(
                "day_of_week", "out_of_range", "day_of_week must be 0-6 (Mon=0)"
            )
        rh = _norm_int(n.get("required_headcount"))
        if rh is None or rh < 0 or rh > 1000:
            return None, _row_error(
                "required_headcount", "out_of_range", "required_headcount must be 0-1000"
            )
        interval_start_minutes = None
        if not _is_blank(n.get("interval_start_minutes")):
            interval_start_minutes = _norm_int(n.get("interval_start_minutes"))
            if (
                interval_start_minutes is None
                or interval_start_minutes < 0
                or interval_start_minutes >= 1440
                or interval_start_minutes % 30 != 0
            ):
                return None, _row_error(
                    "interval_start_minutes",
                    "out_of_range",
                    "interval_start_minutes must be 0..1410 in 30-min steps",
                )

        site = db.scalar(select(Site).where(Site.code == site_code))
        if site is None:
            return None, _row_error("site_code", "unknown_site", f"Unknown site_code '{site_code}'")
        team = db.scalar(select(Team).where(Team.code == team_code, Team.site_id == site.id))
        if team is None:
            return None, _row_error(
                "team_code", "unknown_team", f"Unknown team_code '{team_code}' for site"
            )
        roles = list(db.scalars(select(JobRole).where(JobRole.code == role_code)).all())
        if not roles:
            return None, _row_error(
                "role_code", "unknown_job_role", f"Unknown role_code '{role_code}'"
            )
        role = roles[0]
        blocks = list(
            db.scalars(
                select(ShiftBlock).where(
                    ShiftBlock.code == block_code, ShiftBlock.site_id == site.id
                )
            ).all()
        )
        if not blocks:
            return None, _row_error(
                "block_code",
                "unknown_shift_block",
                f"Unknown block_code '{block_code}' for site",
            )
        block = blocks[0]
        return {
            "template_name": template_name,
            "site": site,
            "team": team,
            "job_role": role,
            "shift_block": block,
            "day_of_week": dow,
            "interval_start_minutes": interval_start_minutes,
            "required_headcount": rh,
        }, None

    def _find_template(self, db: OrmSession, r: dict[str, Any]) -> DemandTemplate | None:
        return db.scalar(
            select(DemandTemplate).where(
                DemandTemplate.site_id == r["site"].id,
                DemandTemplate.team_id == r["team"].id,
                DemandTemplate.name == r["template_name"],
            )
        )

    def _find_row(
        self, db: OrmSession, template_id: int, r: dict[str, Any]
    ) -> DemandTemplateRow | None:
        stmt = select(DemandTemplateRow).where(
            DemandTemplateRow.template_id == template_id,
            DemandTemplateRow.day_of_week == r["day_of_week"],
            DemandTemplateRow.job_role_id == r["job_role"].id,
            DemandTemplateRow.shift_block_id == r["shift_block"].id,
        )
        if r["interval_start_minutes"] is None:
            stmt = stmt.where(DemandTemplateRow.interval_start_minutes.is_(None))
        else:
            stmt = stmt.where(
                DemandTemplateRow.interval_start_minutes == r["interval_start_minutes"]
            )
        return db.scalar(stmt)

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        r, err = self._resolve(db, normalized)
        if err:
            return "error", None, err
        payload = {
            "template_name": r["template_name"],
            "site_code": r["site"].code,
            "team_code": r["team"].code,
            "day_of_week": r["day_of_week"],
            "role_code": r["job_role"].code,
            "block_code": r["shift_block"].code,
            "interval_start_minutes": r["interval_start_minutes"],
            "required_headcount": r["required_headcount"],
        }
        t = self._find_template(db, r)
        if t is None:
            return "create", payload, None
        existing = self._find_row(db, t.id, r)
        if existing is None:
            return "create", payload, None
        if existing.required_headcount == r["required_headcount"]:
            return "skip", payload, None
        return "update", payload, None

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        r, err = self._resolve(db, normalized)
        if err:
            raise ValueError(err["message"])
        actor = context.actor_user_id if context is not None else None
        t = self._find_template(db, r)
        if t is None:
            t = DemandTemplate(
                site_id=r["site"].id,
                team_id=r["team"].id,
                name=r["template_name"],
                active=True,
                created_by=actor,
                updated_at=utcnow(),
            )
            db.add(t)
            db.flush()
        existing = self._find_row(db, t.id, r)
        if existing is None:
            row = DemandTemplateRow(
                template_id=t.id,
                day_of_week=r["day_of_week"],
                job_role_id=r["job_role"].id,
                shift_block_id=r["shift_block"].id,
                interval_start_minutes=r["interval_start_minutes"],
                required_headcount=r["required_headcount"],
            )
            db.add(row)
            db.flush()
            return "create", {"template_id": t.id, "row_id": row.id}
        if existing.required_headcount == r["required_headcount"]:
            return "skip", {"template_id": t.id, "row_id": existing.id}
        existing.required_headcount = r["required_headcount"]
        db.flush()
        return "update", {"template_id": t.id, "row_id": existing.id}


class _UnsupportedAdapter(ImportAdapter):
    def __init__(self, import_type: str, message: str, code: str = "unsupported_type"):
        self.import_type = import_type
        self._message = message
        self._code = code

    def dry_run_row(self, db: OrmSession, normalized: dict[str, Any]) -> RowResult:
        return "error", None, _row_error(None, self._code, self._message)

    def apply_row(
        self, db: OrmSession, normalized: dict[str, Any], *, context: CommitContext | None = None
    ) -> ApplyResult:
        raise ValueError(self._message)


ADAPTERS: dict[str, ImportAdapter] = {
    "sites": SitesAdapter(),
    "teams": TeamsAdapter(),
    "job_roles": JobRolesAdapter(),
    "skills": SkillsAdapter(),
    "shift_blocks": ShiftBlocksAdapter(),
    "shift_templates": ShiftTemplatesAdapter(),
    "shift_patterns": ShiftPatternsAdapter(),
    "pattern_slots": PatternSlotsAdapter(),
    "holidays": HolidaysAdapter(),
    "employees": EmployeesAdapter(),
    "employee_skills": EmployeeSkillsAdapter(),
    "pattern_assignments": PatternAssignmentsAdapter(),
    "availability": AvailabilityAdapter(),
    "time_off": TimeOffAdapter(),
    "users": UsersAdapter(),
    "demand_history": DemandHistoryAdapter(),
    "demand_template": DemandTemplateAdapter(),
    # explicit out-of-scope types
    "attendance": _UnsupportedAdapter(
        "attendance", "attendance import is post-MVP and not supported."
    ),
}


def _write_invite_csv(batch_id: int, invites: list[dict[str, str]]) -> Path:
    p = invite_csv_path(batch_id)
    # one-time file: overwrite if exists (fresh commit context)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["employee_number", "email", "user_id", "invite_token"])
        for inv in invites:
            w.writerow(
                [
                    inv.get("employee_number", ""),
                    inv.get("email", ""),
                    inv.get("user_id", ""),
                    inv.get("token", ""),
                ]
            )
    return p


def run_commit(
    db: OrmSession,
    *,
    batch: ImportBatch,
    allow_partial: bool,
    deactivate_missing: bool = False,
    actor_user_id: int | None = None,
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

    if deactivate_missing and not adapter.supports_deactivate_missing:
        raise ProblemError(
            status=400,
            code="deactivate_missing_unsupported",
            detail=(
                "deactivate_missing is only supported for employees and teams "
                f"(not {import_type})."
            ),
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
    batch.options = {
        **(batch.options or {}),
        "allow_partial": bool(allow_partial),
        "deactivate_missing": bool(deactivate_missing),
    }
    batch.updated_at = utcnow()
    db.flush()

    counts = {"create": 0, "update": 0, "skip": 0, "error": 0, "committed": 0, "skipped": 0}
    context = CommitContext(actor_user_id=actor_user_id, deactivate_missing=deactivate_missing)

    def _apply_all() -> None:
        for i, r in enumerate(rows, start=1):
            if check_cancel and (i % 200 == 0):
                check_cancel()
            # rows present in file (even if errored) count as "seen" for deactivate_missing
            file_key = adapter.collect_seen_key(r.normalized or {})
            if r.status == "error":
                if allow_partial:
                    if file_key:
                        context.seen_keys.add(file_key)
                    r.status = "skipped"
                    r.action = "skip"
                    counts["skipped"] += 1
                    counts["skip"] += 1
                    continue
                raise ValueError(f"row {r.row_number} has errors")
            try:
                action, _diff = adapter.apply_row(db, r.normalized or {}, context=context)
                r.status = "committed"
                r.action = action
                counts[action] = counts.get(action, 0) + 1
                counts["committed"] += 1
                if file_key:
                    context.seen_keys.add(file_key)
            except Exception as exc:
                if file_key:
                    context.seen_keys.add(file_key)
                if allow_partial:
                    r.status = "skipped"
                    r.action = "error"
                    r.errors = (r.errors or []) + [_row_error(None, "commit_error", str(exc)[:300])]
                    counts["skipped"] += 1
                    counts["error"] += 1
                    continue
                raise
        # deactivate missing (only supported types; option validated above)
        if deactivate_missing:
            counts["deactivated"] = adapter.deactivate_missing(db, seen_keys=context.seen_keys)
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

    # write invite CSV (one-time) after commit success in-memory
    invites_meta = None
    if context.invites:
        _write_invite_csv(batch.id, context.invites)
        invites_meta = {"count": len(context.invites), "downloaded_at": None}

    batch.status = ImportStatus.COMMITTED.value
    batch.committed_at = utcnow()
    batch.error_count = sum(1 for r in rows if r.status == "error")
    batch.result = {
        **(batch.result or {}),
        "commit": {
            "ok": True,
            "counts": counts,
            "allow_partial": allow_partial,
            "deactivate_missing": deactivate_missing,
        },
        **({"invites": invites_meta} if invites_meta is not None else {}),
    }
    batch.updated_at = utcnow()
    db.flush()
    # V06-S5 optional hook point (feature-flagged, off by default)
    try:
        from libreschedule.services.job_schedules import maybe_trigger_demand_import_forecast

        maybe_trigger_demand_import_forecast(db, batch=batch)
    except Exception:
        pass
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
    deactivate_missing = bool(
        (job.payload or {}).get("deactivate_missing")
        or (batch.options or {}).get("deactivate_missing")
    )
    actor_user_id = getattr(job, "created_by", None)
    ctx.set_progress(10, "committing")
    result = run_commit(
        ctx.db,
        batch=batch,
        allow_partial=allow_partial,
        deactivate_missing=deactivate_missing,
        actor_user_id=actor_user_id,
        check_cancel=ctx.check_cancel,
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
