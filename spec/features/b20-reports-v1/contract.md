# Feature: B20 — Reports v1

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B20 (F#17) · Depends: B16 (schedule store/lifecycle), B09 (time-off).  
**Foundation refs:** `spec/features/foundation/contract.md` F#17, AC-19, §5 RBAC (`reports` R Admin/Analyst, ESS denied), §9 (pagination, problem+json, `x-permission`, no monetary fields).  
**Owner amendments:** MVP `scheduled vs actual` uses approved time-off only; attendance import is post-MVP (`attendance_records` importer deferred). No monetary/rate/tax/pay fields anywhere.  
**UX refs:** `docs/plan/04-ux-ui.md` AN-09 Reports.

## Owner decisions (2026-12-30)
1. **Reports scope = published schedules only** (default; no status filter in v1). All report queries read only assignments/schedules in `published` status.
2. **Missing demand target => `required_headcount=null` / `coverage_pct="not_available"`** (never 0 denominator). Fill rate likewise uses `not_available` when total/required denominator is unknown/missing; no fabricated 100%.

## Behavior
Admin/Analyst can view standard operational reports for coverage %, fill rate, absences, hours, and overtime hours, plus scheduled vs actual, filtered by site/team/date range. Reports scope is **published schedules only** (v1, no status filter). Each report shows summary tiles, a paginated table, and a chart; results can be exported as CSV. "Actual" in MVP is derived from approved time-off (actual absence) and otherwise treated as scheduled (no attendance capture/import).

## Acceptance criteria
1. **AC-B20-1 (report endpoints + RBAC):** `GET /api/v1/reports/{kind}` supports `kind` in `coverage`, `fill-rate`, `absences`, `hours`, `scheduled-vs-actual` (exact names in OpenAPI). Admin and Analyst receive 200; ESS/unauthenticated receive 403/401. Routes declare `x-permission: reports:read`, require auth, and return RFC 7807 errors with stable `code`.
2. **AC-B20-2 (filters + pagination):** Each report accepts `site_id` (required), `team_id` (optional), `date_from`, `date_to` (required, ISO `YYYY-MM-DD`, inclusive, `date_from <= date_to`; bounded max range documented in OpenAPI, e.g. 366 days) and standard list pagination (`page`, `page_size` default 50 max 100) with `{items,total,page,page_size}` response. Invalid filters return 400 `code=invalid_report_filter`. Reports query published schedules only (no status filter).
3. **AC-B20-3 (coverage % and fill rate):** `coverage` returns per day (and aggregate) `required_headcount`, `assigned_headcount`, `open_shift_count`, `coverage_pct = assigned/required*100` (0 when required is 0 and assigned is 0; 100% cap not applied; defined in response metadata). `fill-rate` returns `filled_shifts`, `total_shifts` (filled + open), `fill_rate_pct`. Required counts use schedule assignment demand context available to B16/B14 for the selected scope; rows with no demand target are included with `required_headcount=null` and coverage/fill marked `not_available` (no fabricated denominator, never 0).
4. **AC-B20-4 (absences):** `absences` reports approved time-off absence counts/hours impact per employee/day within scope. Source is approved `time_off_days`/requests (B09) only; pending/declined/cancelled do not count. Response includes employee, team, date, time-off type, partial/full-day indicator, and summary totals. No attendance-record import source is used.
5. **AC-B20-5 (hours and overtime hours only):** `hours` returns scheduled hours and overtime hours per employee and aggregates (team/site/period totals). Scheduled hours are derived from assignment shift template duration/break rules; overtime hours are computed by configured rule `settings.schedule.constraints`/`overtime.rules` (MVP default weekly over contracted hours, per Q3 default). Response contains hours/overtime_hours numeric values only and **no monetary/cost/rate/pay/tax/bonus fields**; schema guard/test asserts no payroll field names.
6. **AC-B20-6 (scheduled vs actual, MVP definition):** `scheduled-vs-actual` compares scheduled assignments against actual status using approved time-off only: if an approved time-off day exists for the employee/date, actual=`absent_time_off` (or partial variant) and scheduled assignment (if any) is flagged as missed due to approved absence; otherwise actual=`as_scheduled`. Response includes a `definition` field/string: "Actual derived from approved time-off only; attendance import post-MVP." No `attendance_records` import dependency.
7. **AC-B20-7 (CSV export):** `GET /api/v1/reports/{kind}/export?format=csv` (same filters, no pagination required; server streams) returns `text/csv` with stable columns matching the report definition and a header row. Export is Admin/Analyst only, audited as `report.export` (kind, filters, actor). CSV contains no monetary columns.
8. **AC-B20-8 (Reports UI):** Frontend Reports page (`/reports`, AN-09) provides tabs Coverage, Fill rate, Absences, Hours & overtime hours, Scheduled vs actual; site/team/date-range filters; summary tiles + table + chart; definition note for scheduled-vs-actual ("actual = approved time-off"). Export CSV button triggers download and shows progress/error state. Empty/loading/error/403 states follow UI rules; no monetary column rendered.

## Non-goals
- No attendance import/capture and no `attendance_records` ingestion in MVP (post-MVP per owner decision).
- No monetary/cost/payroll/tax/rate values, no cost reports.
- No custom report builder, saved report definitions, or scheduled email delivery.
- No ESS access to org-wide reports (ESS remains self-scoped elsewhere).
- No real-time streaming dashboard; normal request/response + CSV download.
- No new background job unless export is implemented async (v1 may stream synchronously within timeout).

## Interfaces / data
- **APIs (`/api/v1`):**
  - `GET /reports/coverage`
  - `GET /reports/fill-rate`
  - `GET /reports/absences`
  - `GET /reports/hours`
  - `GET /reports/scheduled-vs-actual`
  - `GET /reports/{kind}/export?format=csv` (or per-kind export routes; same permission)
- **Query params (all reports):** `site_id` (req), `team_id` (opt), `date_from` (req), `date_to` (req), `page`, `page_size`; export omits pagination.
- **Data sources (read-only):** `schedules`/`schedule_assignments` (B16, published by default for operational reporting; see Open decision), `shift_templates` (duration/break), `employees`/teams/sites/job roles, `time_off_requests`/`time_off_days` approved (B09), `demand_history` or schedule demand snapshot where available (B14/B18 context), `settings` overtime/constraint keys (B07/B16).
- **Security:** RBAC `reports:read` Admin/Analyst only; no ESS data leakage; audit on export; rate limits standard; no PII in logs beyond IDs. OpenAPI includes `x-permission`.
- **UI:** `frontend/src/pages/ReportsPage.tsx` (or existing Reports route) with tabs/components; uses generated API client only.

## Test plan
Commands (validator runs from repo root unless noted):
- `pytest backend/tests/integration/test_reports_rbac.py` — AC-B20-1 (Admin/Analyst 200, ESS 403, unauth 401, x-permission present).
- `pytest backend/tests/integration/test_reports_coverage_fill.py` — AC-B20-2/3 (filters, pagination, coverage/fill formulas, no-demand-target handling, date-range bounds).
- `pytest backend/tests/integration/test_reports_absences.py` — AC-B20-4 (approved-only absences, partial/full day, cancelled/pending excluded).
- `pytest backend/tests/integration/test_reports_hours_overtime.py` — AC-B20-5 (scheduled hours, overtime by configured rule, no monetary fields).
- `pytest backend/tests/integration/test_reports_scheduled_vs_actual.py` — AC-B20-6 (approved time-off => absent_time_off else as_scheduled, definition field present).
- `pytest backend/tests/integration/test_reports_export.py` — AC-B20-7 (CSV columns/header, filter parity, audit event `report.export`, no monetary columns).
- `pytest backend/tests/integration/test_reports.py` — AC-19 reconciliation against seeded fixtures (coverage %, fill rate, absences, hours, overtime hours, scheduled vs actual).
- `pytest backend/tests/test_no_payroll_schema.py` (or existing payroll guard) — AC-B20-5/AC-19 no monetary field/schema.
- `make api-check` — OpenAPI drift/x-permission.
- `cd frontend && npm run test -- --run ReportsPage` — AC-B20-8 tab/filter/render/export states.
- `cd frontend && npm run test` and `cd frontend && npm run build` — no regressions.
- Manual UAT (Analyst/Admin, QA): filter by site/team/date, export CSV, confirm scheduled-vs-actual note and absence-only actuals; ESS cannot access Reports nav/route.

## Risk tier
**Tier 2 (normal).** Read-only reporting endpoints plus UI; no migration required (reads existing B16/B09/B07/B14 data). Main risks: inconsistent metric definitions vs fixtures (mitigated by AC-19 fixture reconciliation tests) and slow aggregate queries (mitigated by indexed date/site/team filters and bounded date range).

## Rollback
Revert the PR and redeploy prior image; no data migration. No stored report data is mutated. Remove/disable Reports nav entry if frontend rolled back independently.

## Open decisions
None (resolved by owner decisions 2026-12-30).
