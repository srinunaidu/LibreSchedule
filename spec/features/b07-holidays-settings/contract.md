# Feature: B07 — Holidays + settings

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11).**  
**Slice:** B07 (`docs/plan/03-build-plan.md` §4 B07, F#NEW). Depends on B02 (RBAC/audit), B05 (sites). Unblocks B10/B14/B15/B16. Aligns with foundation contract (AD-8/17, §4 settings, §5 RBAC settings row, §9 audit/API) and B05/B06 patterns.

## Owner decisions (2026-12-30)
- Workweek is a separate typed key `workweek` (in addition to others) for clarity.
- No bulk-add endpoint; single-create is sufficient (UI may loop if needed later).

## Behavior
Admins configure org/policy settings (typed JSON keys) and maintain a per-site holiday calendar. Analysts can read settings and holidays (read-only) so planning screens (demand grid, schedule warnings) can overlay holidays and respect workweek/policy defaults. All setting mutations and holiday mutations are audited.

## Acceptance criteria
1. **AC-B07-1 (migration 0008_holidays_settings):** Forward-only Alembic migration creates `holidays` and `settings`. `holidays`: `id` bigint identity pk, `site_id` bigint FK `sites.id` (on delete RESTRICT) not null, `date` date not null, `name` text not null, `created_at`/`updated_at` timestamptz not null server_default now(); unique `(site_id, date)` (`uq_holidays_site_date`); index `(site_id, date)`. `settings`: `key` text pk, `value` jsonb not null, `updated_by` bigint FK `users.id` (on delete SET NULL) null, `updated_at` timestamptz not null server_default now() (per foundation §4). Migration applies cleanly on existing DB; schema/payroll guard remains green.
2. **AC-B07-2 (holiday validation):** Create/update rejects unknown `site_id` (404), empty name, duplicate `(site_id, date)` (409 `conflict`). Date is ISO `YYYY-MM-DD`. Delete removes the row (Admin only); deleting missing row is 404. List supports filters `site_id` (required for calendar view, optional for admin list), `date_from`, `date_to`, `q` (name contains, case-insensitive), pagination (default 50, max 100) deterministic by `date, id`.
3. **AC-B07-3 (settings keys + typing):** `GET/PUT /api/v1/settings/{key}` supports only typed keys: `org`, `workweek`, `schedule.defaults`, `forecast.defaults`, `overtime.rules`, `update_check`, `backup`. Unknown key → 404 `not_found`. Value must be a JSON object; server validates known fields per key (rejects wrong types/unknown enum values) with 422 `validation_error` and stable field codes. Unknown extra fields are rejected (strict) to keep config deterministic. `workweek` shape: `{week_start:"mon", workdays:[1..7]}` (ISO weekday ints, Mon=1 default `[1,2,3,4,5]`). Defaults are returned when a key has no stored row (read does not auto-create). PUT upserts and sets `updated_by`/`updated_at`.
4. **AC-B07-4 (RBAC/CSRF):** `settings`: Admin Full (read+update), Analyst read-only, ESS denied. `holidays`: Admin create/read/update/delete; Analyst read-only; ESS denied. All routes declare `x-permission`; mutating routes require CSRF. Unauthenticated 401, unauthorized 403, must-change-password blocked per B02.
5. **AC-B07-5 (audit):** Successful mutations emit same-transaction audit rows: `settings.update` (resource_type=`setting`, resource_id null, before/after key+value snapshot, actor/request/ip/ua) and `org.holiday.create|update|delete` (resource_type=`holiday`, resource_id=holiday id, before/after snapshot). No secrets stored; append-only audit rules unchanged. `org.holiday.*` falls under existing Analyst audit prefix `org.`.
6. **AC-B07-6 (API shape):** Endpoints (OpenAPI + generated TS client): `GET /api/v1/settings` (list known keys with effective values; Admin/Analyst), `GET /api/v1/settings/{key}`, `PUT /api/v1/settings/{key}`. `GET /api/v1/holidays`, `POST /api/v1/holidays`, `GET /api/v1/holidays/{holiday_id}`, `PATCH /api/v1/holidays/{holiday_id}`, `DELETE /api/v1/holidays/{holiday_id}`. Errors use RFC 7807/problem+json stable codes (`not_found`, `conflict`, `validation_error`, `forbidden`, `unauthenticated`). `GET /api/v1/holidays` includes `site_id` and date range filters for demand-grid overlay consumption.
7. **AC-B07-7 (frontend Holidays page):** Admin/Analyst screen (ADM-12) in existing shell: site selector, year/month calendar/list view, add/edit/delete holiday (Admin only controls), duplicate-date inline error, loading/empty/error/forbidden states. Keyboard-accessible form/table; strings in `i18n/strings.ts`; uses generated API client + CSRF. Analyst sees read-only view (no mutating controls).
8. **AC-B07-8 (frontend Settings page):** Admin/Analyst screen (ADM-13 subset for B07): sections for Org, Workweek, Schedule defaults, Forecast defaults, Overtime rules, Update check, Backup. Admin can edit/save per section (audited on save); Analyst read-only. Validation errors shown inline; save shows success/failure toast; unknown server validation codes rendered as generic field error. No email/SSO/secret fields exposed.

## Non-goals
- No setup wizard/config export-import/headless apply (B10).
- No demand grid, forecast engine, solver, schedule editor, or notifications (B14/B15/B16/B19/B21).
- No holiday import adapter (B13) and no bulk-add endpoint required beyond single create (UI may loop); bulk API deferred.
- No new roles/permission model redesign; no OIDC; no backup execution/update-check job (B11).
- No payroll/money fields; no per-user settings.

## Interfaces / data
**Migration:** `0008_holidays_settings` (revises `0006_workforce`). Follow existing migration style (bigint identity, timestamptz server_default now(), named FK/unique/check/index).

**Tables:**
- `holidays`: id pk; `site_id` FK sites.id not null; `date` date not null; `name` text not null; `created_at`/`updated_at` timestamptz not null. Unique `(site_id, date)`. Index `(site_id, date)`.
- `settings`: `key` text pk; `value` jsonb not null; `updated_by` FK users.id null on delete set null; `updated_at` timestamptz not null. Seed no rows (defaults are code-defined).

**Settings key schemas (code-defined, strict):**
- `org`: `{name:string, default_timezone?:IANA string, brand_name?:string}` (minimal; no secrets).
- `workweek`: `{week_start:"mon", workdays:int[1..7] unique sorted subset}`.
- `schedule.defaults`: `{horizon_weeks:int 1..8, publish_lead_days:int 0..30, solver_time_cap_seconds:int 5..300}`.
- `forecast.defaults`: `{horizon_weeks:int 1..8, method:"dow_trend"|"dow_median"}`.
- `overtime.rules`: `{weekly_hours_threshold:"contracted"|"fixed", fixed_hours?:number>0<=168, daily_hours?:number>0<=24, seventh_day?:bool}` (hours-only; no money).
- `update_check`: `{enabled:bool, repo?:string}`.
- `backup`: `{retention_days:int 1..365, path?:string}`.

**RBAC/permissions additions (`core/permissions.py`):** `settings.read` (admin,analyst), `settings.update` (admin); `holidays.read` (admin,analyst), `holidays.create|update|delete` (admin). Add to OpenAPI `x-permission` and RBAC matrix tests.

**API:** new routers `backend/libreschedule/api/v1/settings.py`, `holidays.py` (or `org.py` extension; prefer separate `holidays.py`/`settings.py` for clarity) registered in router. Pydantic request/response models; reuse pagination/audit/ProblemError patterns.

**Audit:** `write_audit` same transaction. Actions: `settings.update`, `org.holiday.create`, `org.holiday.update`, `org.holiday.delete`. Before/after include key/value or holiday fields.

**Frontend:** routes/pages `HolidaysPage.tsx`, `SettingsPage.tsx` (or split per area) wired in router + AppShell nav (Admin/Analyst; Settings visible read-only to Analyst per nav). Strings in `i18n/strings.ts`. Generated client only.

## Test plan
- `uv run pytest backend/tests/test_migrations.py -q` (0008 applies on empty/existing DB).
- `uv run pytest backend/tests/test_no_payroll_schema.py -q`.
- New `backend/tests/test_holidays_service.py` — duplicate (site,date) conflict, unknown site, date range filter, name validation.
- New `backend/tests/test_settings_service.py` — key whitelist, strict schema validation per key, unknown field/type rejection, default-return when missing, upsert updates `updated_by`.
- New `backend/tests/test_holidays_integration.py` — CRUD, pagination/filters, audit rows (`org.holiday.*`), CSRF required on mutations.
- New `backend/tests/test_settings_integration.py` — list/get/put, defaults, audit `settings.update` before/after, CSRF on PUT.
- New/updated RBAC matrix tests (e.g. `test_rbac_matrix_b07.py`) — Admin manage, Analyst read, ESS denied for all settings/holidays routes.
- `uv run pytest backend/tests/test_openapi_contract.py -q` and `make api-check` (routes + `x-permission`).
- Frontend: `pnpm -C frontend test` for Holidays/Settings page render, Admin controls vs Analyst read-only, validation/error states.
- Validator commands (recorded): `cd backend && uv run ruff check . && uv run mypy . && uv run pytest`; `cd frontend && npm run lint && npm run typecheck && npm run test && npm run build`.

## Risk tier
**2 (normal).** Additive migration (two new tables) and new endpoints/screens. No existing table/data mutation; settings values are bounded by strict validation. Holiday delete is Admin-only and isolated.

## Rollback
Revert PR and redeploy previous image. If migration 0008 applied, roll forward with corrective migration only (no downgrade policy); pre-deploy backup/restore per B27 procedure if needed. No background jobs or external side effects.

## Open decisions
Resolved by owner (2026-12-30):
1. **Workweek key shape:** `workweek` is a separate typed key (in addition to others) for clarity. (Resolved.)
2. **Holiday bulk-add API:** No bulk-add endpoint; single-create is sufficient. (Resolved.)
