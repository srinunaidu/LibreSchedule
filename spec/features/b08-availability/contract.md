# Feature: B08 — Availability

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11).**  
**Slice:** B08 (F#9). Depends on B06. Unblocks B13/B16/B21. Aligns with foundation contract §4 (availability_rules/overrides), §5 RBAC (`availability_rules / overrides`: Admin Full; Analyst R+U on-behalf, audited; ESS S:Full), §9 audit/API/CSRF, and B06 workforce patterns.

## Owner decisions (2026-12-30)
1. **Analyst scope:** Analyst is R+U only on availability (no create/delete), per foundation §5. On-behalf mutations audited.
2. **Overlapping windows:** Reject overlapping same-day windows in service validation with 409 `overlap` (deterministic; uniqueness still blocks exact duplicates).

## Behavior
Admins and Analysts manage associate availability on behalf (Analyst read+update only, audited). Associates manage their own weekly availability rules and date exceptions via `/me/availability` self endpoints (no client-supplied employee id). Availability is readable for scheduling resolution (AC-13) and shown in the Associate detail Availability tab and the ESS Availability page (basic).

## Acceptance criteria
1. **AC-B08-1 (migration 0009_availability).** Forward-only Alembic migration creates `availability_rules` and `availability_overrides` per foundation §4. `availability_rules`: `id` bigint identity pk, `employee_id` FK employees.id (RESTRICT) not null, `weekday` smallint not null (1=Mon..7=Sun), `kind` enum/text `available|unavailable` not null, `start_time` time null, `end_time` time null; unique `(employee_id, weekday, kind, start_time, end_time)` NULLS NOT DISTINCT; index `(employee_id, weekday)`. `availability_overrides`: `id` bigint identity pk, `employee_id` FK employees.id (RESTRICT) not null, `date` date not null, `kind` `available|unavailable` not null, `start_time` time null, `end_time` time null, `note` text null, `created_by` FK users.id (SET NULL) null, `created_at` timestamptz not null default now(); unique `(employee_id, date, kind)`; index `(employee_id, date)`. Migration applies cleanly; schema/payroll guard remains green.
2. **AC-B08-2 (validation).** Reject unknown employee (404), invalid weekday/kind/time (422 `validation_error`). Window rules: `start_time` and `end_time` must be both null or both set; when set `start_time < end_time` (same-day window; no midnight crossing in v1). Full-day rule/override uses null start/end. `available` rules are same-day windows; a weekday with no rules means "no preference". Duplicate per uniqueness constraint returns 409 `conflict`. Override `date` is ISO `YYYY-MM-DD`.
3. **AC-B08-3 (self endpoints).** `GET/POST/PATCH/DELETE /api/v1/me/availability/rules` and `/api/v1/me/availability/overrides` (and item routes by id) operate only on the session user's linked employee; server binds employee from session and ignores any client-supplied `employee_id`. No linked employee -> 404 `not_found`. ESS cannot read/mutate another employee's availability.
4. **AC-B08-4 (admin/analyst on-behalf).** Admin has Full CRUD on `/api/v1/employees/{employee_id}/availability-rules` and `/availability-overrides` (and item routes). Analyst has read + update on-behalf only (no create/delete) per foundation §5; Analyst mutations require audited before/after and are rejected where role lacks permission (403). All on-behalf writes record actor and target employee.
5. **AC-B08-5 (RBAC/CSRF).** Routes declare `x-permission`: `availability.read` (admin, analyst), `availability.read_self` (admin, analyst, ess), `availability.create|delete` (admin, ess-self only via `/me`), `availability.update` (admin, analyst, ess-self). Mutating routes require CSRF. Unauthenticated 401, unauthorized 403, must-change-password blocked per B02.
6. **AC-B08-6 (audit).** Same-transaction audit rows for every mutation: `availability.rule.create|update|delete`, `availability.override.create|update|delete`. Snapshot includes employee_id, weekday/date, kind, times, note (override), and actor/request metadata; no secrets. On-behalf vs self is distinguishable by actor vs employee owner in record context.
7. **AC-B08-7 (resolution query).** Service function resolves effective availability for an employee on a date: date override(s) take precedence over weekday rules; no rules/override => "no preference" (available for scheduling). Result shape is deterministic and covered by unit tests; feeds scheduling inputs (foundation AC-13 / B16).
8. **AC-B08-8 (frontend).** Associate detail (ADM-06) gains an Availability tab (read for Analyst, manage for Admin) listing weekly rules and date exceptions with add/edit/delete controls per role. ESS Availability page (ESS-03, basic) provides weekly grid (Mon–Sun windows / no preference) and exceptions list with add/edit/delete; uses generated API client + CSRF; loading/empty/error/forbidden states; keyboard-accessible labels. No schedule-change-request workflow (B23/Q6).

## Non-goals
- No schedule generation/solver consumption beyond resolution function (B16/B17).
- No schedule change-request routing for edits touching published shifts (B16/B23, Q6) — UI shows no such workflow.
- No availability import adapter (B13) beyond schema readiness.
- No bulk copy across employees, no team-default availability, no recurring exception patterns.
- No midnight-crossing windows, no per-minute timezone conversion beyond site-local date context.
- No new roles/permission model redesign; no payroll/money fields.

## Interfaces / data
**Migration:** `0009_availability` (revises `0008_holidays_settings` or current head). Uses existing bigint identity/timestamptz/FK/index conventions.

**Tables (foundation §4):**
- `availability_rules`: id pk; employee_id FK employees.id not null; weekday smallint not null check 1..7; kind rule_kind not null; start_time time null; end_time time null. Unique (employee_id, weekday, kind, start_time, end_time) NULLS NOT DISTINCT. Check `(start_time is null) = (end_time is null)` and `(start_time is null or start_time < end_time)`.
- `availability_overrides`: id pk; employee_id FK employees.id not null; date date not null; kind rule_kind not null; start_time time null; end_time time null; note text null; created_by FK users.id null; created_at timestamptz not null. Unique (employee_id, date, kind). Check time null-pair and ordering as rules.

**API (`/api/v1`, OpenAPI + generated TS client):**
- `GET /api/v1/employees/{employee_id}/availability-rules` (`availability.read`)
- `POST /api/v1/employees/{employee_id}/availability-rules` (`availability.create`, Admin)
- `PATCH /api/v1/employees/{employee_id}/availability-rules/{rule_id}` (`availability.update`, Admin/Analyst)
- `DELETE /api/v1/employees/{employee_id}/availability-rules/{rule_id}` (`availability.delete`, Admin)
- `GET/POST/PATCH/DELETE /api/v1/employees/{employee_id}/availability-overrides[/{override_id}]` (same permission shape)
- `GET /api/v1/me/availability/rules` / `POST` / `PATCH /{rule_id}` / `DELETE /{rule_id}` (`availability.read_self` / create/update/delete as S:Full)
- `GET/POST/PATCH/DELETE /api/v1/me/availability/overrides[/{override_id}]` (self-scoped)

Self endpoints ignore client-supplied employee id/body field; employee resolved from authenticated session user.employee_id.

**RBAC:** add `availability.read|read_self|create|update|delete` to code-defined permission map; add OpenAPI `x-permission`; add RBAC matrix tests. Analyst audit scope already includes `availability.` prefix.

**Audit:** `write_audit` same transaction; actions `availability.rule.create|update|delete`, `availability.override.create|update|delete`; before/after snapshots.

**Frontend:** `AvailabilityTab` component on `AssociateDetailPage` (or embedded section) and `EssAvailabilityPage.tsx` route/nav entry for ESS. Strings in `i18n/strings.ts`. Generated client only.

## Test plan
- `uv run pytest backend/tests/test_migrations.py -q` (0009 applies).
- `uv run pytest backend/tests/test_no_payroll_schema.py -q`.
- New `backend/tests/test_availability_service.py` — weekday/kind/time validation, null-pair rule, duplicate conflict, override precedence resolution, no-preference default.
- New `backend/tests/test_availability_integration.py` — admin CRUD, analyst read+update only (create/delete 403), on-behalf audited before/after, CSRF on mutations, duplicate/validation errors.
- New `backend/tests/test_availability_self.py` — `/me/availability/*` binds to session employee, ignores client employee_id, ESS CRUD own, cross-employee access impossible, no-linked-employee 404.
- New/updated RBAC matrix tests (`test_rbac_matrix_b08.py` or matrix fixture) covering admin/analyst/ess per route.
- `uv run pytest backend/tests/test_openapi_contract.py -q` and `make api-check`.
- Frontend: `pnpm -C frontend test` for Availability tab (admin manage / analyst read-only) and ESS availability page (render, add window/exception, error states).
- Validator commands (recorded): `cd backend && uv run ruff check . && uv run mypy . && uv run pytest`; `cd frontend && npm run lint && npm run typecheck && npm run test && npm run build`.

## Risk tier
**2 (normal).** Additive migration (two tables) and new endpoints/UI. Integrity-sensitive window/overlap rules are validated in service; no existing data mutation.

## Rollback
Revert PR and redeploy previous image. If migration 0009 applied, roll forward with corrective migration only (no downgrade policy); pre-deploy backup/restore per B27 procedure if needed. No background jobs or external side effects.

## Open decisions
None (owner decisions recorded above).