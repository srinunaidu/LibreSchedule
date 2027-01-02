# Phase 4 & 5 Delivery Notes

Migration: `0023_fk_hardening` (revises `0022_phase1_2_ops`).

## Phase 4 — Analytics, exports & automation recipes
- **Multi-site analytics**: `GET /api/v1/reports/analytics/overview` returns per-site published-schedule employees, teams, schedules, assigned/open shifts, fill rate, scheduled/overtime hours, and absence days plus totals. Reports UI shows the site comparison table with date filters and refresh.
- **XLSX exports**: direct report export (`GET /api/v1/reports/{kind}/export?format=xlsx`) and queued/scheduled report runs accept `format=csv|xlsx`; artifacts store the correct content type and download as `.xlsx`. Reports UI exposes a CSV/XLSX format selector for direct and scheduled exports.
- **Automation recipes** (V06-S5 schedule engine):
  - `schedule.auto_publish` — publishes ready future draft schedules in a horizon (optional `site_id`, `horizon_weeks`), writes audit rows, notifies affected employees, and reports per-schedule failures.
  - `schedule.stale_draft_cleanup` — deletes old past-week draft schedules (`older_than_days`, optional `site_id`) with audit entries.
  - `schedule.shift_reminders` — sends deduplicated daily in-app/email reminders for upcoming published shifts (`days_ahead`).
  - Automation UI includes one-click recipe presets and all kinds are creatable/runnable from Automation.
- **Scheduled report completion**: report export jobs create a `report_ready` notification (in-app + email) for the schedule owner; report runs keep SHA-256, row count, file name, and content type.
- **Saved report presets / views**: Reports page schedules already preserve current site/team/date/format filters as a reusable automation preset; reports defaults now accept `xlsx`.

## Phase 5 — Hardening, compliance & PWA shell
- **FK hardening**: `schedule_edit_audits.schedule_id`, `site_id`, `assignment_id`, and `actor_user_id` are now real foreign keys with `ON DELETE SET NULL`. The append-only trigger still blocks any UPDATE/DELETE except FK-driven nullification. The audit hash chain now hashes an immutable FK-independent payload; migration `0023` rehashes existing rows so verification stays valid after related rows are deleted.
- **Schema integrity proof**: all `id` surrogate keys remain Identity columns; all `*_id` columns are FK-backed except the documented polymorphic/correlation allowlist (`audit_log.resource_id`, `audit_log.request_id`, `schedule_change_requests.source_id`, `schedule_edit_audits.request_id`). Guarded by `backend/tests/test_schema_integrity.py` and exercised by `backend/tests/test_phase4_5.py`.
- **Compliance controls**:
  - Typed `compliance` settings (`audit_retention_days`, `legal_hold`, `export_include_metadata`) in Settings UI/API.
  - `GET /api/v1/admin/compliance/pack` downloads a JSON compliance pack (counts, compliance config, schedule audit chain verification, recent audit log) and writes a `compliance.pack.export` audit event.
  - `GET /api/v1/admin/permissions/matrix` returns roles and the full permission matrix (Admin only). Admin center displays the matrix and compliance pack download.
- **Import mapping templates**: Imports page can save the current column mapping locally per import type and re-apply it on later batches.
- **PWA / offline shell**: `manifest.webmanifest`, service worker (`/sw.js`), theme/icon metadata, and production-only service worker registration. HTML navigations are network-first with cached fallback; static assets are cache-first; `/api`, `/health*`, and `/ready*` are never cached.
- **Compact global UI**: shared CSS tokens and a global compact layer reduce typography, spacing, tables, forms, buttons, tabs, panels, modals, drawers, and mobile touch sizes consistently across all pages and tabs.

## Validation dataset
- `python -m libreschedule.validation_employees --apply --count 500` idempotently updates `SAMPLE-0001..0500` with 500 unique Indian names/work emails, 2 site locations (Bengaluru/Mumbai), 6 teams, 5 job roles, 3 skills per employee (8 skills total), realistic weekly hours, and seniority dates. See `docs/sample-data.md`.

## Verification
- Backend: `ruff check . ../scripts`, `mypy libreschedule tests migrations`, full `pytest` (634 tests) against PostgreSQL.
- Frontend: ESLint, `tsc --noEmit`, Vitest (160 tests), production build/prerender.
- OpenAPI contract regenerated (`api-spec/openapi.yaml`) and TS schema regenerated (`frontend/src/api/generated/schema.d.ts`).
