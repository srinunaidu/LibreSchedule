# Feature: B09 — Time-off

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11)  
**Plan ref:** `docs/plan/03-build-plan.md` B09 (F#10) · Depends: B06, B03  
**Foundation refs:** `spec/features/foundation/contract.md` §4 (time_off_types, time_off_requests, time_off_days, time-off state machine), §5 RBAC (time_off_types/requests), §8 (time_off import columns), §9 (audit/CSRF/rate limits/problem+json), AC-12, AC-21 (decision notifications)

## Behavior
Employees (ESS) submit and track time-off requests; Admin/Analyst review them. Approved requests create per-day claims that block scheduling overlap and feed availability/scheduled-vs-actual (Q4). Decisions generate in-app notifications and audit records.

## Acceptance criteria
1. **AC-B09-1 (migration `0010_time_off`):** Alembic migration creates `time_off_types` (`id`, `code` unique, `name`, `counts_as_absence bool`, `archived_at`) and `time_off_requests` (`id`, `employee_id` FK, `type_id` FK, `start_date`, `end_date`, `partial_day` enum `full|am|pm`, `reason`, `status` enum `submitted|approved|declined|cancelled`, `submitted_at`, `decided_by` FK users null, `decided_at`, `decision_note`, timestamps) with `check(end_date >= start_date)` and `check(partial_day='full' OR start_date=end_date)`; creates `time_off_days` (`request_id` FK, `employee_id` FK, `date`, `status`) PK `(request_id,date)`, partial unique `(employee_id,date) WHERE status='approved'`, indexes per foundation §4. `alembic upgrade head` on empty DB passes.
2. **AC-B09-2 (state machine):** Legal transitions only: create→`submitted`; `submitted`→`approved|declined|cancelled` (owner cancel before decision); `approved`→`cancelled` (Admin only). Any other transition returns 409 problem+json `code=invalid_transition`. Integration test covers each illegal edge.
3. **AC-B09-3 (approve + overlap):** Approve is transactional: sets request decided fields, writes `time_off_days` rows for every date in `[start_date,end_date]` with request status `approved`. A second approve creating a conflicting approved day for the same employee returns 409 `code=time_off_overlap` and leaves no partial rows. Partial-day request allowed only when start_date=end_date (enforced by DB + API validation).
4. **AC-B09-4 (ESS self-scope):** `POST /api/v1/me/time-off`, `GET /api/v1/me/time-off` (cursor-paginated), `POST /api/v1/me/time-off/{id}/cancel` act only on the session's linked employee; any client-supplied `employee_id` is ignored/rejected. ESS can cancel only own `submitted` request; cannot approve/decline. Cross-employee read returns 404/403 per policy (no existence leak).
5. **AC-B09-5 (review/decision RBAC):** `GET /api/v1/time-off-requests` (filter status/site/team/date, paginated) and `POST /api/v1/time-off-requests/{id}/approve|decline` available to Admin and Analyst; `POST /api/v1/time-off-requests/{id}/cancel` (approved cancel) available to Admin only. `GET /api/v1/time-off-types` readable by Admin/Analyst/ESS; type CRUD Admin only (`POST/PATCH/DELETE` → 403 for Analyst/ESS). All routes declare `x-permission` and are covered by matrix test.
6. **AC-B09-6 (notifications + audit):** On approve/decline/cancel, system creates a `notifications` row for the request owner (`kind=time_off_decision`, title/body includes dates + outcome + reason when present, link to `/me/time-off`). Audit events emitted in same transaction: `time_off.submit|approve|decline|cancel` with actor, role, resource_id, before/after (no secrets). Mutating routes require valid CSRF; denied mutating attempts audited per foundation.
7. **AC-B09-7 (frontend):** ESS "Time-off" page (ESS-02): form (type, start/end, full/AM/PM for single day, reason), history table with status badges, cancel action for pending. Admin/Analyst time-off review queue (slice-local; B23 unifies later): pending list with requester/date/type context, Approve/Deny with reason, Admin-only cancel-approved action. Loading/empty/error/403 states; keyboard/focus/labels per UI rules.
8. **AC-B09-8 (contracts/guards):** OpenAPI `api-spec/openapi.yaml` updated; generated TS client used by SPA; `make api-check` clean. No payroll columns/fields. Problem+json errors use stable codes (`invalid_transition`, `time_off_overlap`, `time_off_published_conflict`, validation codes).

## Non-goals
- No email/push delivery (in-app notifications only, AD-25).
- No unified approvals inbox (B23) and no swap/availability-change routing (B23/B16) beyond time-off review queue.
- No attendance capture/import (post-MVP per Q4 decision).
- No automatic schedule regeneration on approval; B16/B17 handle solver constraints.
- No balance/accrual ledger, no payroll export.

## Interfaces / data
- **Migration:** `backend/alembic/versions/0010_time_off.py` (depends on employees/users migrations). Enums `time_off_status`, `partial_day` (reuse if already present).
- **APIs (v1):**
  - `GET/POST /api/v1/time-off-types` (Admin create), `PATCH /api/v1/time-off-types/{id}` (Admin), `GET /api/v1/time-off-types/{id}`.
  - `GET /api/v1/time-off-requests` (Admin/Analyst, filters: `status,employee_id,site_id,team_id,from,to,page,page_size`).
  - `GET /api/v1/time-off-requests/{id}` (Admin/Analyst; owner via /me).
  - `POST /api/v1/time-off-requests/{id}/approve` body `{decision_note?}` (Admin/Analyst).
  - `POST /api/v1/time-off-requests/{id}/decline` body `{decision_note?}` (Admin/Analyst).
  - `POST /api/v1/time-off-requests/{id}/cancel` body `{decision_note?}` (Admin; approved-only path).
  - `GET/POST /api/v1/me/time-off` (ESS, cursor pagination on list).
  - `POST /api/v1/me/time-off/{id}/cancel` (ESS, submitted only).
- **Data rules:** approve writes `time_off_days` atomically and sets request status/decider/timestamp in same tx. Approved-day overlap => 409 `time_off_overlap`. Admin cancel of approved request blocked with 409 `time_off_published_conflict` when a published `schedule_assignment` exists for the employee on any affected date (check applies only when schedule tables/data exist; no-op before B16).
- **Security:** permission map entries for `time_off_types` (Admin full, Analyst R, ESS R) and `time_off_requests` (Admin full incl cancel approved; Analyst R+approve/decline; ESS S:C/S:R/S:cancel(submitted)). CSRF on mutations, standard rate limits, audit events per §9. No PII in logs beyond ids.
- **Frontend:** `frontend/src/features/timeOff/` ESS page + review queue page; routes `/me/time-off` (ESS) and `/time-off` (Admin/Analyst); sidebar entries per role.

## Test plan
- `pytest backend/libreschedule/tests/integration/test_time_off.py` — AC-B09-2/3/4/5/6 (state machine, overlap 409, self-scope/isolation, RBAC allow/deny, notifications+audit rows).
- `pytest backend/libreschedule/tests/integration/test_migrations.py -k 0010` — AC-B09-1 (upgrade head on empty DB; constraints).
- `pytest backend/libreschedule/tests/integration/test_openapi_contract.py -k time_off` — AC-B09-8 (routes present, x-permission, spec diff clean via `make api-check`).
- `pytest backend/libreschedule/tests/unit/test_time_off_rules.py` — partial-day/date validation, transition matrix pure logic.
- `pnpm -C frontend test --run src/features/timeOff` — AC-B09-7 form validation, list/cancel states, review queue actions (mocked API).
- `make api-check` / CI green (ruff, mypy, pytest, vitest, openapi diff, schema guard) — AC-B09-8 / DoD.

## Risk tier
**Tier 2 (normal).** New additive tables/APIs/UI; no destructive migration, no auth/crypto change, no deployment change. Overlap constraint prevents double-booked approved leave.

## Rollback
Revert the PR and redeploy previous image. DB rollback: take backup before deploy; if rollback needed, restore backup or run a forward `0011` downgrade-equivalent migration dropping `time_off_days`, `time_off_requests`, `time_off_types` only if no dependent B16+ data exists (prefer restore-on-clean-stack per ops runbook). Feature has no cross-service state outside DB.

## Decisions (2026-12-30, Owner)
1. **Approved-cancel vs published schedule (B16 boundary):** RESOLVED. Approved-cancel returns 409 `time_off_published_conflict` when an overlapping published schedule assignment exists for the employee on an affected day. Because schedule tables land in B16, the check is implemented defensively (no-op until schedule tables exist) — do not block B09 on B16.
2. **Review UI placement:** RESOLVED. B09 ships a standalone `/time-off` review queue page (Admin/Analyst); B23 will unify into the approvals inbox later.

## Open decisions
None.