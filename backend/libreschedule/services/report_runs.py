# SPDX-License-Identifier: Apache-2.0
"""Report export runs (V06-S7). Generates CSV artifacts and stores metadata."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.errors import ProblemError
from libreschedule.models.report_run import ReportRun
from libreschedule.services.reports import (
    ReportFilters,
    report_absences,
    report_coverage,
    report_fill_rate,
    report_hours,
    report_scheduled_vs_actual,
    validate_filters,
)

REPORT_COLUMNS: dict[str, list[str]] = {
    "coverage": [
        "date",
        "required_headcount",
        "assigned_headcount",
        "open_shift_count",
        "coverage_pct",
    ],
    "fill-rate": [
        "date",
        "filled_shifts",
        "total_shifts",
        "open_shift_count",
        "fill_rate_pct",
    ],
    "absences": [
        "date",
        "employee_id",
        "employee_name",
        "team_id",
        "team_name",
        "time_off_type",
        "time_off_type_code",
        "partial_day",
        "is_full_day",
        "absence_value",
        "request_id",
    ],
    "hours": [
        "employee_id",
        "employee_name",
        "team_id",
        "team_name",
        "scheduled_hours",
        "overtime_hours",
    ],
    "scheduled-vs-actual": [
        "date",
        "employee_id",
        "employee_name",
        "team_id",
        "team_name",
        "assignment_id",
        "shift_template_id",
        "scheduled",
        "actual",
        "missed_due_to_approved_absence",
        "time_off_type",
        "partial_day",
    ],
}

KIND_TO_FN = {
    "coverage": report_coverage,
    "fill-rate": report_fill_rate,
    "absences": report_absences,
    "hours": report_hours,
    "scheduled-vs-actual": report_scheduled_vs_actual,
}

# Accept legacy/alternate names used by job payloads.
KIND_ALIASES = {
    "fill_rate": "fill-rate",
    "scheduled_vs_actual": "scheduled-vs-actual",
}


def normalize_kind(kind: str) -> str:
    k = KIND_ALIASES.get(kind.strip(), kind.strip())
    if k not in REPORT_COLUMNS:
        raise ProblemError(status=404, code="not_found", detail="Report kind not found.")
    return k


def _csv_val(v: Any) -> Any:
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return ""
    return v


def _parse_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def filters_from_payload(payload: dict[str, Any]) -> ReportFilters:
    return validate_filters(
        site_id=int(payload["site_id"]) if payload.get("site_id") is not None else None,
        team_id=int(payload["team_id"]) if payload.get("team_id") is not None else None,
        date_from=_parse_date(payload.get("date_from")),
        date_to=_parse_date(payload.get("date_to")),
        page=1,
        page_size=100,
    )


def _export_dir() -> Path:
    settings = get_settings()
    base = Path(settings.data_dir)
    path = base / "report_exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _collect_all_rows(db: OrmSession, *, kind: str, f: ReportFilters) -> list[dict[str, Any]]:
    fn = KIND_TO_FN[kind]
    all_items: list[dict[str, Any]] = []
    page = 1
    while True:
        page_f = ReportFilters(
            site_id=f.site_id,
            team_id=f.team_id,
            date_from=f.date_from,
            date_to=f.date_to,
            page=page,
            page_size=100,
        )
        result = fn(db, f=page_f)
        items = result.get("items") or []
        all_items.extend(items)
        total = int(result.get("total") or 0)
        if len(all_items) >= total or not items:
            break
        page += 1
        if page > 10000:
            break
    return all_items


def _render_csv(kind: str, rows: list[dict[str, Any]]) -> bytes:
    cols = REPORT_COLUMNS[kind]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _csv_val(row.get(k)) for k in cols})
    return buf.getvalue().encode("utf-8")


def render_xlsx(columns: list[str], rows: list[dict[str, Any]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "report"
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([_csv_val(row.get(col)) for col in columns])
    ws.freeze_panes = "A2"
    for idx, col in enumerate(columns, start=1):
        max_len = max(
            [len(str(col))]
            + [len(str(_csv_val(row.get(col)) or "")) for row in rows[:200]]
        )
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(
            45, max(10, max_len + 2)
        )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def create_report_run(
    db: OrmSession,
    *,
    kind: str,
    filters: dict[str, Any],
    created_by: int | None,
    job_id: int | None = None,
) -> ReportRun:
    run = ReportRun(
        job_id=job_id,
        kind=kind,
        filters=filters,
        status="running",
        created_by=created_by,
    )
    db.add(run)
    db.flush()
    return run


def execute_report_run(
    db: OrmSession,
    *,
    run: ReportRun,
) -> ReportRun:
    kind = normalize_kind(run.kind)
    f = filters_from_payload(run.filters)
    rows = _collect_all_rows(db, kind=kind, f=f)
    fmt = str((run.filters or {}).get("format") or "csv").lower()
    if fmt not in {"csv", "xlsx"}:
        fmt = "csv"
    if fmt == "xlsx":
        data = render_xlsx(REPORT_COLUMNS[kind], rows)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        data = _render_csv(kind, rows)
        content_type = "text/csv; charset=utf-8"
    sha = hashlib.sha256(data).hexdigest()
    out_dir = _export_dir()
    file_name = (
        f"report-{kind}-{f.date_from.isoformat()}-{f.date_to.isoformat()}-run{run.id}.{fmt}"
    )
    path = out_dir / file_name
    path.write_bytes(data)
    run.kind = kind
    run.row_count = len(rows)
    run.sha256 = sha
    run.storage_path = str(path)
    run.file_name = file_name
    run.content_type = content_type
    run.status = "succeeded"
    run.completed_at = datetime.now(UTC)
    run.error = None
    db.flush()
    return run


def fail_report_run(db: OrmSession, *, run: ReportRun, error: str) -> ReportRun:
    run.status = "failed"
    run.error = error[:2000]
    run.completed_at = datetime.now(UTC)
    db.flush()
    return run


def get_report_run_or_404(db: OrmSession, run_id: int) -> ReportRun:
    run = db.get(ReportRun, run_id)
    if run is None:
        raise ProblemError(status=404, code="not_found", detail="Report run not found.")
    return run


def list_report_runs(
    db: OrmSession, *, limit: int, offset: int, kind: str | None = None
) -> tuple[list[ReportRun], int]:
    stmt = select(ReportRun)
    if kind:
        stmt = stmt.where(ReportRun.kind == normalize_kind(kind))
    total = len(list(db.scalars(stmt).all()))
    items = list(db.scalars(stmt.order_by(ReportRun.id.desc()).limit(limit).offset(offset)).all())
    return items, total


def resolve_download_path(run: ReportRun) -> Path:
    if run.status != "succeeded" or not run.storage_path:
        raise ProblemError(status=404, code="not_found", detail="Report artifact not available.")
    path = Path(run.storage_path)
    # Scope to configured export dir.
    base = _export_dir().resolve()
    resolved = path.resolve()
    if base not in resolved.parents and resolved != base:
        raise ProblemError(status=404, code="not_found", detail="Report artifact not available.")
    if not resolved.exists() or not resolved.is_file():
        raise ProblemError(status=404, code="not_found", detail="Report artifact not available.")
    return resolved
