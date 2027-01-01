# Feature: B16 — Schedule store, lifecycle, policy settings + presets

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B16 (F#13 store part) · Depends: B06, B07, B08, B09  
**Foundation refs:** `spec/features/foundation/contract.md` F#13, §4 (schedules, schedule_assignments, solver_runs, schedule_change_requests TBD, swap_requests), §5 RBAC (schedules, schedule_assignments, solver_runs, jobs), §9 (audit/CSRF/rate limits/problem+json/Idempotency-Key), AC-15, AC-21; Q6/A26 decisions.  
**UX refs:** `docs/plan/04-ux-ui.md` AN-04/AN-05/AN-06/AN-07, ESS-01/ESS-03/ESS-04.

## Owner decisions (2026-12-30)
1. **Change-request approve semantics (Q6/B23 flow):** Approving a change-request marks it approved, audits it, and auto-creates a new draft version of the affected published schedule (idempotent, same as "new version from published") so the Analyst has a working draft; it does not auto-edit assignments. The draft creation is idempotent (if a draft already exists for that site/week, reuse it / no-op conflict-safe).
2. **Solver-run endpoints in B16:** B16 ships `solver_runs` as read-only records (list/get). `POST /solver-runs` (start) and cancel return `501 code=solver_not_available` until B17 adds execution. B17 adds start/cancel.

## Behavior
Admin/Analyst manage versioned site × ISO-week schedules through a draft → published → archived lifecycle. Drafts can be manually edited (including open-shift cells) before publish; publishing freezes assignments and supersedes the prior published version for the same site/week. ESS reads only their own published assignments via `/me/schedule`. Scheduling policy/constraint knobs and named presets are stored as audited settings for the solver (B17+). ESS availability/time-off edits that touch already-published shifts are routed as Analyst-reviewed schedule change requests (Q6; reviewed in B23 inbox).

## Acceptance criteria
1. **AC-B16-1 (migration `0014_schedules`):** Alembic migration creates `schedules`, `schedule_assignments`, `solver_runs` per foundation §4 (all fields, FKs, checks, uniques/indexes, enums `schedule_status`), including: `schedules` unique `(site_id,week_start,version)`, partial unique `(site_id,week_start)` where status in (`draft`,`published`), `week_start` Monday check; `schedule_assignments` partial unique `(schedule_id,employee_id,date)` when employee_id not null, unique `(schedule_id,date,shift_template_id,coalesce(employee_id,0))`, indexes `(schedule_id,date)`/`(employee_id,date)`, `date` within schedule week check; `solver_runs` indexes/status fields. Also creates `schedule_change_requests` (see Interfaces) for Q6 routing. `alembic upgrade head` on empty DB passes; schema/payroll guard passes.
2. **AC-B16-2 (lifecycle/state machine):** Legal transitions: create→`draft`; `draft`→`published` (publish) or `draft` deleted (Admin/Analyst per RBAC); `published`→`archived` only by superseding publish of a later version or explicit archive action (Admin/Analyst). Any other transition returns 409 `code=invalid_transition`. Exactly one row per `(site_id, week_start)` may be `draft` or `published`; violating create/publish returns 409 `code=schedule_version_conflict`.
3. **AC-B16-3 (new version + supersede):** "New version from published" creates a draft with `version = prior.version+1`, `supersedes_id=prior.id`, copying prior assignments as editable draft rows (`source` preserved; manual edits allowed after). Publishing a draft that has `supersedes_id` archives the superseded published row atomically in the same transaction (`status=archived`, `archived_at` set). Published rows are immutable (no assignment mutation, no field edits except archival metadata by system).
4. **AC-B16-4 (manual edit/open shifts):** Draft-only assignment APIs support add/update/remove and open-shift cells (`employee_id=null`). Validation: employee/shift belong to schedule site/team context, date within week, no duplicate employee-day assignment, shift template active. Edits against non-draft schedule return 409 `invalid_transition`. Writes are audited (`schedule.edit` with before/after).
5. **AC-B16-5 (publish):** `POST /api/v1/schedules/{id}/publish` requires `Idempotency-Key`, runs hard-constraint validation hook (B17 supplies full solver checks; B16 enforces structural checks: draft status, no duplicate employee-day, valid refs, week bounds) and returns 409 `code=schedule_publish_blocked` with violation details when blocked. On success: sets `published`, `published_by/at`, supersedes prior published per AC-B16-3, and records `schedule.publish` audit. Notification dispatch is a post-commit hook (no-op until B21 notification service lands; hook contract recorded).
6. **AC-B16-6 (`/me/schedule` published-only):** `GET /api/v1/me/schedule` (cursor paginated, filter `from/to/site_id`) and `GET /api/v1/me/schedule/{id}` return only assignments from `published` schedules for the session's linked employee (including open-shift visibility only where explicitly assigned? no — ESS sees own assignments only). Client-supplied employee_id ignored. Draft/archived schedules and other employees' assignments are never returned (404/no-leak). `p95 < 500 ms` at 10k seed (indexed by employee_id,date + published status join).
7. **AC-B16-7 (policy settings + presets):** Settings keys (B07 settings store) added/owned: `schedule.defaults` (planning horizon weeks default 4, publish lead time days, auto-create open shifts bool), `schedule.constraints` (max_consecutive_days default 6, max_hours_per_week default from employee, min_rest_hours default 11, fairness_weight_weekends/evenings/hours/overtime default 1.0, overtime_rule `weekly_over_contracted` default per Q3 default), `solver.defaults` (time_limit_s default 30 cap 60, parallelism hint, stability_weight). `GET/PUT /api/v1/settings/{key}` (existing pattern) validates schema; writes audited as `settings.update`. Presets endpoint `POST /api/v1/schedule-presets/apply` (Admin only) applies named constraint preset (`balanced`, `fairness_first`, `coverage_first`, `conservative_overtime`) as a settings overlay (audited, idempotent for same payload); presets do not mutate schedules.
8. **AC-B16-8 (change-request routing, Q6):** When an ESS availability change (B08) or ESS time-off request (B09) touches a date with a published schedule assignment for that employee, the system creates a `schedule_change_requests` row (`status=pending_review`, kind `availability_change|time_off_touch`, source refs, requested_by, site/week/schedule context) and does not mutate the published schedule. The originating ESS action still completes per its own contract (availability saved / time-off submitted) but API response includes `change_request_id` and message indicating Analyst review required for published-shift impact. Analyst/Admin list/decide endpoints: `GET /api/v1/schedule-change-requests`, `POST /api/v1/schedule-change-requests/{id}/approve|reject` (reason required on reject) mark request decided (audited `schedule_change_request.decide`); approve marks approved, audits it, and auto-creates a new draft version of the affected published schedule (idempotent, same as "new version from published") so the Analyst has a working draft; it does not auto-edit assignments. If a draft already exists for that site/week, reuse it (idempotent/no-conflict). ESS sees own requests via `GET /api/v1/me/schedule-change-requests` (read-only).
9. **AC-B16-9 (RBAC/CSRF/audit/OpenAPI):** Permission map: schedules/schedule_assignments Admin Full (draft delete only) / Analyst CRU+generate/publish/archive / ESS denied except `/me/schedule` read published own; schedule_change_requests Admin/Analyst R+decide, ESS S:R+create-via-originating-action; solver_runs R Admin/Analyst (read-only in B16; start/cancel return 501 `code=solver_not_available` until B17). Mutating routes require CSRF; publish idempotency-key. Audit events minimum: `schedule.create|edit|publish|archive|new_version`, `schedule_change_request.create|decide`, `settings.update` (schedule/solver keys). OpenAPI updated with `x-permission`; `make api-check` clean; problem+json stable codes.

## Non-goals
- No CP-SAT solver logic, optimization, or generate execution (B17/B18); `solver_runs` table only.
- No schedule editor UI (B19), no generate/publish dialogs UI (B19).
- No swap/giveaway/open-pool workflow (B22) beyond data-model compatibility.
- No notifications delivery service (B21); only post-commit hook point.
- No automatic schedule rewrite on change-request approval.
- No payroll/cost/money fields; no attendance import.
- No multi-week atomic publish; schedules are per site × ISO week.

## Interfaces / data
- **Migration:** `backend/alembic/versions/0014_schedules.py` (after 0013). Enums: `schedule_status` (if not present), `change_request_kind`, `change_request_status`.
- **Tables (foundation §4):** `schedules`, `schedule_assignments`, `solver_runs` as specified. `schedule_change_requests`: `id`, `site_id` FK, `schedule_id` FK (published), `week_start`, `employee_id` FK, `kind` (`availability_change|time_off_touch`), `status` (`pending_review|approved|rejected|cancelled`), `source_type`, `source_id`, `requested_by_user_id` FK, `decided_by_user_id` FK null, `decided_at`, `decision_note`, `created_at/updated_at`; indexes `(status,created_at)`, `(employee_id,status)`, `(schedule_id)`.
- **APIs (`/api/v1`):**
  - `GET/POST /schedules` (list filter site/week/status; create draft)
  - `GET /schedules/{id}`; `DELETE /schedules/{id}` (draft only)
  - `POST /schedules/{id}/publish` (idempotent), `POST /schedules/{id}/archive`
  - `POST /schedules/{id}/new-version` (from published)
  - `GET/POST/PATCH/DELETE /schedules/{id}/assignments` (draft edit; bulk upsert supported)
  - `GET /me/schedule` (cursor, `from,to`), `GET /me/schedule/assignments/{id}`
  - `GET /schedule-change-requests`, `GET /schedule-change-requests/{id}`, `POST /schedule-change-requests/{id}/approve|reject`
  - `GET /me/schedule-change-requests`
  - `POST /schedule-presets/apply`
  - `GET /solver-runs`, `GET /solver-runs/{id}` (read); `POST /solver-runs` and `POST /solver-runs/{id}/cancel` return 501 `code=solver_not_available` until B17.
- **Settings keys:** `schedule.defaults`, `schedule.constraints`, `solver.defaults` (JSON schema-validated).
- **Cross-slice hooks:** B08 availability upsert and B09 time-off submit/approve paths call a schedule-impact check service (`published_assignment_exists(employee_id, date_range)`) and create `schedule_change_request` when true; B09 approved-cancel conflict check (409 `time_off_published_conflict`) becomes active with schedule tables present.
- **Security:** RBAC per §5; `/me/*` binds to session user, ignores client employee_id; CSRF on mutations; rate limits standard; audit in same transaction; no PII in logs.

## Test plan
- `pytest backend/tests/integration/test_migrations.py -k 0014` — AC-B16-1.
- `pytest backend/tests/integration/test_schedule_lifecycle.py` — AC-B16-2/3/5 (state machine, one active per site/week, new version copy, supersede atomicity, invalid 409s).
- `pytest backend/tests/integration/test_schedule_assignments.py` — AC-B16-4 (draft edit, open-shift null employee, duplicate/invalid ref rejection, published immutability).
- `pytest backend/tests/integration/test_me_schedule.py` — AC-B16-6 (published-only, self-scope, no draft leak, cursor pagination).
- `pytest backend/tests/integration/test_schedule_settings_presets.py` — AC-B16-7 (key validation, preset apply idempotent, audit).
- `pytest backend/tests/integration/test_schedule_change_requests.py` — AC-B16-8 (availability/time-off touching published shift creates request, decide flow, ESS own-read, no schedule mutation on approve).
- `pytest backend/tests/integration/test_schedule_rbac_audit.py` — AC-B16-9 (matrix allow/deny incl ESS isolation, CSRF, idempotency key, audit events).
- Perf smoke: `me/schedule` p95 < 500 ms on 10k seed (perf-marked) — AC-B16-6.
- `make api-check` / CI green (ruff, mypy, pytest, vitest, openapi diff, schema guard).

## Risk tier
**Tier 2 (normal).** Additive migration and new APIs; no auth/crypto/deployment changes. Main risks: lifecycle race (mitigated by partial unique index + transactional publish) and cross-slice hook into B08/B09 (defensive, additive).

## Rollback
Revert PR and redeploy prior image. If migration applied, restore DB from pre-deploy backup before B17+ data depends on schedules (forward-only migration; down only safe on empty/unused tables). Feature is isolated; no existing-table destructive mutation.

## Open decisions
- None (resolved 2026-12-30; see Owner decisions above).
