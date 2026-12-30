# Feature: B06 — Workforce registry

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11)**  
**Slice:** B06 (F#6). Depends on B05. Opens B08/B09/B16/B21.

## Behavior

Admins/Analysts maintain the workforce registry: associates (employees) with site/team/role, contracted hours, employment status, and archive lifecycle; per-employee skills; and effective-dated fixed shift-pattern assignments (including bulk assign). The Associates UI lists and searches employees and shows a detail view with Skills and Pattern assignment sections. Availability and Time-off tabs are present as placeholders linking to B08/B09 (no availability/time-off data or mutations in B06).

## Acceptance criteria

1. **AC-B06-1 (migration/schema).** One Alembic migration creates `employees`, `employee_skills`, `pattern_assignments` per foundation §4: `employees` has identity/contact/site/team/job_role/hours/status/archive fields; unique `employee_number`; unique lower(email) where not null; check `0 < contracted_hours_per_week <= max_hours_per_week <= 168`; FKs/indexes as specified. `employee_skills` pk `(employee_id, skill_id)`, optional `level`. `pattern_assignments` has employee/pattern/effective range/created_by/created_at with index `(employee_id, effective_from desc)`. Migration applies cleanly from empty DB and is reversible only by forward fix (project policy).

2. **AC-B06-2 (employee validation).** Create/update rejects: unknown site/team/job_role, `team.site_id != employee.site_id`, invalid hours bounds, duplicate `employee_number`, duplicate email (case-insensitive), invalid/unknown `employment_status`. Errors are RFC 7807 `validation_error`/`conflict` with stable codes (`site_mismatch`, `conflict`, `validation_error`).

3. **AC-B06-3 (archive & hard-delete semantics).** Employees use `archived_at` soft archive (archive/restore). Archived employees are excluded from default lists but readable by id and listable with `archived=true`. Hard delete is Admin-only and allowed only when unreferenced by dependent rows (skills, pattern assignments, users.employee_id, future schedule/time-off refs); otherwise 409 `conflict`. Analyst cannot hard-delete.

4. **AC-B06-4 (employee skills).** Admin/Analyst can add/update/remove skills for an employee. Duplicate (employee, skill) is rejected (409). Skill and employee must exist; removing a non-existent link is 404. Employee detail returns skills.

5. **AC-B06-5 (pattern assignment overlap).** Creating/updating a pattern assignment rejects overlapping active ranges for the same employee (`effective_to` null = open-ended). Overlap check is transactional (service-level) and returns 409 `pattern_assignment_overlap` including the conflicting assignment id/dates. `pattern.site_id` must equal `employee.site_id`; effective range requires `effective_from <= effective_to` when `effective_to` is set.

6. **AC-B06-6 (bulk assign).** `POST /api/v1/pattern-assignments/bulk` assigns one pattern+effective range to multiple employees atomically by default: any overlap/site mismatch/validation error fails the whole request with per-employee error details (no partial writes). Success returns created assignment ids/count.

7. **AC-B06-7 (RBAC + CSRF).** All routes declare `x-permission`. Employees/employee_skills: Admin Full (create/read/update/archive/restore/delete where allowed), Analyst CRU (create/read/update; no archive/restore/delete), ESS self-read only via `/me` binding (no client-supplied employee id) for own employee/profile and own skills. Pattern assignments: Admin Full, Analyst CRU, ESS denied. Mutating routes require CSRF. Unauthenticated 401; unauthorized 403.

8. **AC-B06-8 (audit).** Mutations emit audit events in the same transaction: `org.employee.create|update|archive|restore|delete`, `org.employee_skill.create|update|delete`, `org.pattern_assignment.create|update|delete|bulk_create` (or equivalent granular events) with actor, resource id, and before/after (no secrets). Append-only audit rules remain enforced.

9. **AC-B06-9 (search/list performance).** `GET /api/v1/employees` supports pagination (default 50, max 100), `q` (matches employee_number, first/last name, email case-insensitively), and filters `site_id`, `team_id`, `job_role_id`, `employment_status`, `archived`. Seeded 10k-employee perf test shows p95 < 300 ms for list/search (local CI perf harness; recorded in PR evidence).

10. **AC-B06-10 (UI).** Associates list shows search/filters/pagination and opens detail. Associate detail shows overview fields, Skills management, Pattern assignment history/create (effective dates), and visible Availability/Time-off tabs that navigate/link to B08/B09 placeholders (no data mutation). Archived associate is read-only in UI. Keyboard/focus/labels follow shell patterns.

## Non-goals

- Availability rules/overrides, time-off types/requests, or `/me/availability` mutations (B08/B09).
- ESS schedule, swaps, notifications, or self-service profile edit beyond existing auth profile (B16/B21/B03).
- Import adapters / bulk provisioning (B12/B13).
- Solver, demand, forecast, attendance, payroll/money fields.
- New roles or permission-model redesign; no Manager role.

## Interfaces / data

**Migration:** `b06_workforce_registry` (name may be adjusted to repo convention).

**Tables (foundation §4):**
- `employees` — id bigint identity pk; `employee_number` text not null unique; `first_name` text not null; `last_name` text not null; `email` citext null; `site_id` fk sites not null; `team_id` fk teams null; `job_role_id` fk job_roles not null; `employment_status` enum(`active|leave|inactive|terminated`) not null; `contracted_hours_per_week` numeric(5,2) not null; `max_hours_per_week` numeric(5,2) not null; `seniority_date` date null; `archived_at` timestamptz null; `created_at`/`updated_at` timestamptz not null. Unique lower(email) where email not null. Check hours bounds. Indexes `(team_id)`, `(site_id)`, `(job_role_id)`, plus search-supporting btree on `(last_name, first_name)` (and/or employee_number already unique).
- `employee_skills` — `employee_id` fk employees, `skill_id` fk skills, `level` smallint null; pk `(employee_id, skill_id)`; index `(skill_id)`.
- `pattern_assignments` — id bigint identity pk; `employee_id` fk employees not null; `pattern_id` fk shift_patterns not null; `effective_from` date not null; `effective_to` date null; `created_by` fk users null; `created_at` timestamptz not null. Index `(employee_id, effective_from desc)`. No DB exclusion constraint required in v1; overlap enforced in service transaction (documented).

**Service rules:** team.site_id == employee.site_id; pattern.site_id == employee.site_id; overlap detection for active ranges per employee (ranges [from,to] inclusive; null to = infinity); bulk assign validates all rows before commit.

**API ( `/api/v1`, OpenAPI-updated, generated TS client):**
- `GET/POST /employees` (`employees.read|create`)
- `GET/PATCH /employees/{employee_id}` (`employees.read|update`)
- `POST /employees/{employee_id}/archive|restore` (`employees.archive`)
- `DELETE /employees/{employee_id}` (`employees.delete`, Admin only)
- `GET /employees/{employee_id}/skills` (`employee_skills.read`)
- `PUT /employees/{employee_id}/skills/{skill_id}` (upsert/add, `employee_skills.create|update`) / `DELETE .../{skill_id}` (`employee_skills.delete`) (exact shape may follow existing CRUD style; permissions declared per route)
- `GET /employees/{employee_id}/pattern-assignments` (`pattern_assignments.read`)
- `POST /pattern-assignments` and `POST /pattern-assignments/bulk` (`pattern_assignments.create`)
- `PATCH /pattern-assignments/{assignment_id}` (`pattern_assignments.update`)
- `DELETE /pattern-assignments/{assignment_id}` (`pattern_assignments.delete`, Admin) or archive-style end-date update per implementation choice (prefer explicit end-date update; hard delete only for erroneous unreferenced rows, Admin).
- `GET /me/employee` and `GET /me/employee/skills` (`employees.read`/`employee_skills.read` self-scoped; binds to session user.employee_id; 404 if no linked employee). No client-supplied employee id accepted.

**RBAC/permissions additions:** add `employees.*`, `employee_skills.*`, `pattern_assignments.*` cells to code-defined map consistent with foundation §5. Update OpenAPI `x-permission` and RBAC matrix tests.

**Audit:** use existing `write_audit` in same DB transaction; actions prefixed `org.employee*` / `org.pattern_assignment*` so Analyst audit scope (`org.` prefix) covers reads by role.

## Test plan

- `uv run pytest backend/tests/test_migrations.py -q` (migration head / upgrade clean).
- `uv run pytest backend/tests/test_no_payroll_schema.py -q` (guard).
- New `backend/tests/test_workforce_service.py` — hours/email/status validation, team-site mismatch, overlap detection (including open-ended ranges), bulk-assign atomic failure.
- New `backend/tests/test_workforce_integration.py` — CRUD/archive/restore/hard-delete rules, skill add/remove, pattern assignment overlap 409, bulk assign, audit rows emitted, CSRF required on mutations.
- New/updated `backend/tests/test_rbac_matrix_b06.py` (or extend matrix fixture) — Admin/Analyst/ESS allow-deny per route including ESS `/me` binding and cross-employee denial.
- `uv run pytest backend/tests/test_openapi_contract.py -q` and `make api-check` — spec/routes/x-permission parity.
- Perf harness (B28-grade harness reused): `uv run pytest backend/tests/test_perf_api.py -k employees_10k -q` or equivalent benchmark script; record p95 < 300 ms on 10k seeded employees.
- Frontend: `pnpm -C frontend test` for Associates list/detail component tests; Playwright/UX smoke: create employee, add skill, assign pattern, see overlap error.

## Risk tier

**2 (normal).** Additive schema + new endpoints/UI; no destructive migration of existing tables. Overlap/hard-delete rules are integrity-sensitive but reversible by data correction.

## Rollback

Revert the PR and redeploy previous image. If migration applied, roll forward with a corrective migration (no automatic downgrade); restore from pre-deploy backup only if data corruption is observed (standard B27 procedure). No background jobs or external side effects.

## Owner decisions (2026-12-30)

1. **ESS self-read surface in B06:** B06 ships only `GET /api/v1/me/employee` (and own skills) self-read endpoints. No list/detail access to other employees. Richer ESS profile UI deferred to B21.
2. **Pattern assignment changes:** Normal changes via PATCH `effective_to` (end assignment) or create new assignment. No hard-delete endpoint in B06 (end-date/replace only). Overlap rejection on create/bulk.

## Open decisions

None.