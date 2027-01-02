# SPDX-License-Identifier: Apache-2.0
"""Operational reports endpoints (B20). Published schedules only."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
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
from libreschedule.core.jobs import enqueue_job
from libreschedule.errors import ProblemError
from libreschedule.services import admin_ops
from libreschedule.services.analytics import multi_site_analytics
from libreschedule.services.report_runs import (
    create_report_run,
    get_report_run_or_404,
    list_report_runs,
    normalize_kind,
    render_xlsx,
    resolve_download_path,
)
from libreschedule.services.reports import (
    ReportFilters,
    report_absences,
    report_coverage,
    report_fill_rate,
    report_hours,
    report_scheduled_vs_actual,
    validate_filters,
)

router = APIRouter(prefix="/reports", tags=["reports"])

ReportKind = Literal["coverage", "fill-rate", "absences", "hours", "scheduled-vs-actual"]


class CoverageItem(BaseModel):
    date: str
    required_headcount: int | None
    assigned_headcount: int
    open_shift_count: int
    coverage_pct: float | str


class FillRateItem(BaseModel):
    date: str
    filled_shifts: int
    total_shifts: int
    open_shift_count: int
    fill_rate_pct: float | str


class AbsenceItem(BaseModel):
    date: str
    employee_id: int
    employee_name: str
    team_id: int | None = None
    team_name: str | None = None
    time_off_type: str
    time_off_type_code: str
    partial_day: str
    is_full_day: bool
    absence_value: float
    request_id: int


class HoursItem(BaseModel):
    employee_id: int
    employee_name: str
    team_id: int | None = None
    team_name: str | None = None
    scheduled_hours: float
    overtime_hours: float


class ScheduledVsActualItem(BaseModel):
    date: str
    employee_id: int
    employee_name: str
    team_id: int | None = None
    team_name: str | None = None
    assignment_id: int | None = None
    shift_template_id: int | None = None
    scheduled: bool
    actual: str
    missed_due_to_approved_absence: bool
    time_off_type: str | None = None
    partial_day: str | None = None


class ReportResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    summary: dict[str, Any]
    definition: str | None = None


def _filters(
    *,
    site_id: int | None,
    team_id: int | None,
    date_from: date | None,
    date_to: date | None,
    page: int,
    page_size: int,
) -> ReportFilters:
    return validate_filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


def _common_query(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date (YYYY-MM-DD, inclusive)."),
    date_to: date | None = Query(default=None, description="End date (YYYY-MM-DD, inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    return {
        "site_id": site_id,
        "team_id": team_id,
        "date_from": date_from,
        "date_to": date_to,
        "page": page,
        "page_size": page_size,
    }


def _csv_response(
    *, filename: str, columns: list[str], rows: list[dict[str, Any]]
) -> StreamingResponse:
    def _iter() -> Iterator[str]:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        yield buf.getvalue()
        for row in rows:
            buf = io.StringIO()
            writer = csv.DictWriter(
                buf, fieldnames=columns, extrasaction="ignore", lineterminator="\n"
            )
            writer.writerow({k: _csv_val(row.get(k)) for k in columns})
            yield buf.getvalue()

    return StreamingResponse(
        _iter(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _xlsx_response(
    *, filename: str, columns: list[str], rows: list[dict[str, Any]]
) -> StreamingResponse:
    data = render_xlsx(columns, rows)
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _csv_val(v: Any) -> Any:
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return ""
    return v


REPORT_COLUMNS: dict[str, list[str]] = {
    "coverage": [
        "date",
        "required_headcount",
        "assigned_headcount",
        "open_shift_count",
        "coverage_pct",
    ],
    "fill-rate": ["date", "filled_shifts", "total_shifts", "open_shift_count", "fill_rate_pct"],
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


def _run_report(kind: str, db: OrmSession, f: ReportFilters) -> dict[str, Any]:
    if kind == "coverage":
        return report_coverage(db, f=f)
    if kind == "fill-rate":
        return report_fill_rate(db, f=f)
    if kind == "absences":
        return report_absences(db, f=f)
    if kind == "hours":
        return report_hours(db, f=f)
    if kind == "scheduled-vs-actual":
        return report_scheduled_vs_actual(db, f=f)
    raise ProblemError(status=404, code="not_found", detail="Report kind not found.")


def _validate_kind(kind: str) -> str:
    if kind not in REPORT_COLUMNS:
        raise ProblemError(status=404, code="not_found", detail="Report kind not found.")
    return kind


@router.get(
    "/coverage",
    operation_id="reports_coverage",
    summary="Coverage report (published schedules only)",
    openapi_extra={"x-permission": "reports.read"},
)
def get_coverage_report(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportResponse:
    f = _filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return ReportResponse(**report_coverage(db, f=f))


@router.get(
    "/fill-rate",
    operation_id="reports_fill_rate",
    summary="Fill rate report (published schedules only)",
    openapi_extra={"x-permission": "reports.read"},
)
def get_fill_rate_report(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportResponse:
    f = _filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return ReportResponse(**report_fill_rate(db, f=f))


@router.get(
    "/absences",
    operation_id="reports_absences",
    summary="Absences report (approved time off only)",
    openapi_extra={"x-permission": "reports.read"},
)
def get_absences_report(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportResponse:
    f = _filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return ReportResponse(**report_absences(db, f=f))


@router.get(
    "/hours",
    operation_id="reports_hours",
    summary="Hours and overtime report (published schedules only, no monetary values)",
    openapi_extra={"x-permission": "reports.read"},
)
def get_hours_report(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportResponse:
    f = _filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return ReportResponse(**report_hours(db, f=f))


@router.get(
    "/scheduled-vs-actual",
    operation_id="reports_scheduled_vs_actual",
    summary="Scheduled vs actual report (actual = approved time off only)",
    openapi_extra={"x-permission": "reports.read"},
)
def get_scheduled_vs_actual_report(
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportResponse:
    f = _filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return ReportResponse(**report_scheduled_vs_actual(db, f=f))


class AnalyticsOverviewOut(BaseModel):
    date_from: str
    date_to: str
    generated_at: datetime
    items: list[dict[str, Any]]
    totals: dict[str, Any]


@router.get(
    "/analytics/overview",
    operation_id="reports_analytics_overview",
    response_model=AnalyticsOverviewOut,
    summary="Multi-site analytics overview (published schedules only)",
    openapi_extra={"x-permission": "reports.read"},
)
def analytics_overview(
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD"),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD"),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> AnalyticsOverviewOut:
    return AnalyticsOverviewOut.model_validate(
        multi_site_analytics(db, date_from=date_from, date_to=date_to)
    )


@router.get(
    "/{kind}/export",
    operation_id="reports_export_csv",
    summary="Export report as CSV (published schedules only; audited)",
    openapi_extra={"x-permission": "reports.export"},
)
def export_report_csv(
    kind: str,
    request: Request,
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    format: str = Query(default="csv", description="Export format (csv only)."),
    ctx: AuthContext = Depends(require_permission("reports.export")),
    db: OrmSession = Depends(get_db),
) -> StreamingResponse:
    admin_ops.ensure_runtime_flag(
        db, "reports_export_enabled", "Report exports are disabled by an administrator."
    )
    kind = _validate_kind(kind)
    fmt = format.lower()
    if fmt not in {"csv", "xlsx"}:
        raise ProblemError(
            status=400,
            code="invalid_report_filter",
            detail="Invalid report filters.",
            errors=[
                {"field": "format", "code": "invalid", "message": "Format must be csv or xlsx"}
            ],
        )
    # export omits pagination (returns all rows in range) by paging through results.
    all_items: list[dict[str, Any]] = []
    page = 1
    while True:
        f_page = validate_filters(
            site_id=site_id,
            team_id=team_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=100,
        )
        result = _run_report(kind, db, f_page)
        all_items.extend(result["items"])
        if len(all_items) >= int(result["total"]):
            break
        if not result["items"]:
            break
        page += 1
        if page > 10000:
            break

    write_audit(
        db,
        action="report.export",
        resource_type="report",
        resource_id=None,
        before=None,
        after={
            "kind": kind,
            "filters": {
                "site_id": site_id,
                "team_id": team_id,
                "date_from": str(date_from) if date_from else None,
                "date_to": str(date_to) if date_to else None,
            },
            "format": fmt,
        },
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.commit()

    filename = f"report-{kind}-{date_from}-{date_to}.{fmt}"
    if fmt == "xlsx":
        return _xlsx_response(filename=filename, columns=REPORT_COLUMNS[kind], rows=all_items)
    return _csv_response(filename=filename, columns=REPORT_COLUMNS[kind], rows=all_items)


class ReportRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int | None = None
    kind: str
    filters: dict[str, Any]
    status: str
    row_count: int | None = None
    sha256: str | None = None
    file_name: str | None = None
    content_type: str
    error: str | None = None
    created_by: int | None = None
    created_at: str | datetime | None = None
    completed_at: str | datetime | None = None


class ReportRunListResponse(BaseModel):
    items: list[ReportRunOut]
    total: int
    limit: int
    offset: int


@router.post(
    "/{kind}/runs",
    operation_id="reports_enqueue_export_run",
    response_model=ReportRunOut,
    status_code=201,
    summary="Enqueue a report export job (V06-S7)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "reports.export"},
)
def enqueue_report_export_run(
    kind: str,
    request: Request,
    site_id: int | None = Query(default=None, description="Site ID (required)."),
    team_id: int | None = Query(default=None, description="Team ID (optional)."),
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD (inclusive)."),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD (inclusive)."),
    format: str = Query(default="csv", description="Export format (csv or xlsx)"),
    ctx: AuthContext = Depends(require_permission("reports.export")),
    db: OrmSession = Depends(get_db),
) -> ReportRunOut:
    fmt = format.lower()
    if fmt not in {"csv", "xlsx"}:
        raise ProblemError(
            status=400,
            code="invalid_report_filter",
            detail="Invalid report filters.",
            errors=[
                {"field": "format", "code": "invalid", "message": "Format must be csv or xlsx"}
            ],
        )
    admin_ops.ensure_runtime_flag(
        db, "reports_export_enabled", "Report exports are disabled by an administrator."
    )
    kind = normalize_kind(kind)
    # validate filters (same as B20)
    validate_filters(
        site_id=site_id,
        team_id=team_id,
        date_from=date_from,
        date_to=date_to,
        page=1,
        page_size=100,
    )
    filters = {
        "site_id": site_id,
        "team_id": team_id,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "format": fmt,
    }
    job = enqueue_job(
        db,
        kind="reports.export",
        payload={"kind": kind, **filters},
        created_by=ctx.user.id,
    )
    run = create_report_run(db, kind=kind, filters=filters, created_by=ctx.user.id, job_id=job.id)
    write_audit(
        db,
        action="report.export",
        resource_type="report_run",
        resource_id=run.id,
        before=None,
        after={"kind": kind, "filters": filters, "job_id": job.id, "mode": "job"},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.commit()
    db.refresh(run)
    return ReportRunOut.model_validate(run)


@router.get(
    "/runs",
    operation_id="report_runs_list",
    response_model=ReportRunListResponse,
    summary="List report export runs (V06-S7)",
    openapi_extra={"x-permission": "reports.read"},
)
def list_report_export_runs(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    kind: str | None = Query(default=None),
    _ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> ReportRunListResponse:
    kind_norm = normalize_kind(kind) if kind else None
    items, total = list_report_runs(db, limit=limit, offset=offset, kind=kind_norm)
    return ReportRunListResponse(
        items=[ReportRunOut.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{run_id}/download",
    operation_id="report_runs_download",
    summary="Download a report export artifact (V06-S7)",
    openapi_extra={"x-permission": "reports.read"},
)
def download_report_run(
    run_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission("reports.read")),
    db: OrmSession = Depends(get_db),
) -> FileResponse:
    run = get_report_run_or_404(db, run_id)
    path = resolve_download_path(run)
    write_audit(
        db,
        action="report.export.download",
        resource_type="report_run",
        resource_id=run.id,
        before=None,
        after={"kind": run.kind, "filters": run.filters, "file_name": run.file_name},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        request_id=request_id(request),
    )
    db.commit()
    return FileResponse(
        path=str(path),
        media_type=run.content_type or "text/csv; charset=utf-8",
        filename=run.file_name or f"report-run-{run.id}.csv",
    )
