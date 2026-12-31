# Feature: B13 — Import adapters + ESS account provisioning

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced).  
**Depends on:** B06 (employees/skills/pattern_assignments), B08 (availability), B09 (time_off_types/requests), B12 (import engine/wizard/jobs).  
**Foundation refs:** F#8, AC-11; §4 enums/tables (`import_type`, `user_tokens`, `users`, `audit_log`); §8 templates/validation/dedupe/provisioning; §9 audit + bulk provisioning.

## Owner decisions (2026-12-30)
1. B13 ships the 14 in-scope adapter types listed below (`sites,teams,job_roles,skills,shift_blocks,shift_templates,shift_patterns,pattern_slots,employees,employee_skills,pattern_assignments,availability,time_off,users`). `demand_history` belongs to B14 (no adapter in B13). `attendance` is post-MVP/unsupported (template/recognition may remain, but adapter/commit returns a clear unsupported/post-MVP error).
2. Invite-link CSV: commit/provisioning result includes invite count only (no plaintext tokens in batch JSON/API responses). Admin-only audited one-time download endpoint returns the CSV (`GET /api/v1/imports/{id}/invites.csv`); file is redacted/deleted after download (or TTL) and download is audited without logging plaintext tokens.

## Behavior
- Admin/Analyst (per RBAC) can import all supported B13 types through the existing B12 wizard (upload→map→validate→dry-run→commit→summary) with a registered adapter per type.
- Adapters upsert by natural key (no duplicates), report per-row `create|update|skip|error` in dry-run/commit, and respect B12 atomic-default / `allow_partial` commit semantics.
- `deactivate_missing=true` (explicit option) is supported only for `employees` and `teams`; it marks missing rows as inactive/archived (never hard-deletes). Other types reject the option.
- Employee rows with `create_ess_account=true` (and a valid email, and no existing linked ESS user) provision an ESS `users` row + a single-use 7-day invite `user_tokens` row; the commit result exposes invite links for Admin distribution and an audited, one-time downloadable invite-link CSV endpoint/artefact.
- Payroll/rate/tax/bonus/salary/wage columns are rejected (`payroll_columns_not_supported`) at parse/validation; no monetary field is accepted or stored.

## Scope (adapters & dependency order)
Supported in this slice (14 types; matches B12 templates and B13 plan row):
1. `sites` (code)  2. `job_roles` (code)  3. `skills` (code)
4. `teams` (site_code+team_code; FK site)
5. `shift_blocks` (site_code+block_code; FK site)
6. `shift_templates` (site_code+template_code; FK site, block, optional skill)
7. `shift_patterns` (site_code+pattern_code; FK site, optional team)
8. `pattern_slots` (pattern_code+week_index+weekday; FK pattern, optional template; blank template = off)
9. `employees` (employee_number; FKs site/team/role; upsert; optional provisioning)
10. `employee_skills` (employee_number+skill_code; FK employee, skill)
11. `pattern_assignments` (employee_number+pattern_code+effective_from; FK employee, pattern; no overlapping active ranges)
12. `availability` (employee_number+weekday+kind+window; FK employee; upsert rule rows per §4 uniqueness)
13. `time_off` (employee_number+type_code+start/end+partial; FK employee, type; creates requests/days per state rules, no auto-approve side effects beyond submitted/imported record)
14. `users` (email; Admin only; role/employee link; no passwords imported)

Out of this slice (separate build-plan owners): `demand_history` (B14 owns table+adapter), `attendance` (post-MVP per owner decision; template may remain but adapter/commit returns a clear unsupported/post-MVP error until enabled).

Dependency order enforced for validation/commit: sites → job_roles/skills → teams → shift_blocks → shift_templates → shift_patterns → pattern_slots → employees → employee_skills/users → pattern_assignments → availability → time_off. References may resolve to rows created earlier in the same batch only where foundation §8 allows (master data); employees/users/time-off types are never auto-created.

## Acceptance criteria
1. **AC-B13-1 (registry/coverage):** `ADAPTERS` (or equivalent registry) registers an adapter for every in-scope type above; `POST /imports/{id}/dry-run` and `commit` no longer return `unsupported_type` for these types.  
   *Check:* `pytest backend/libreschedule/tests/unit/test_import_adapters_registry.py -q`
2. **AC-B13-2 (natural-key upsert/idempotent):** For each in-scope type, committing a valid file creates rows; re-committing the same batch is a no-op; importing the same logical rows again yields `skip` (or update only when a mutable field differs) with zero duplicates. Natural keys follow §8.  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_adapters_upsert.py -q`
3. **AC-B13-3 (dependency/FK validation):** Missing references produce stable row errors (`unknown_site`, `unknown_team`, `unknown_role`, `unknown_skill`, `unknown_employee`, `unknown_shift_block`, `unknown_shift_template`, `unknown_shift_pattern`, `unknown_time_off_type` as applicable); commit is blocked unless `allow_partial=true`.  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_adapters_validation.py -q`
4. **AC-B13-4 (deactivate_missing):** `deactivate_missing=true` is accepted only for `employees` (sets `employment_status=inactive`/archived per model rule) and `teams` (archives); missing rows in file are the only ones affected; option rejected for other types with 400/409 stable code.  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_deactivate_missing.py -q`
5. **AC-B13-5 (payroll rejected):** Any upload containing a payroll token column (`pay`, `salary`, `wage`, `rate`, `tax`, `bonus`) fails with 400 `payroll_columns_not_supported`; no payroll column is persisted/mapped.  
   *Check:* `pytest backend/libreschedule/tests/unit/test_import_payroll_rejected.py -q` (extends B12 coverage)
6. **AC-B13-6 (ESS provisioning):** Employee import row with `create_ess_account=true` and email creates/links an ESS user (`role=ess`, `employee_id` set, `must_change_password=true`, no password) and a single-use invite token expiring in 7 days (stored hashed); re-import does not duplicate user/token; rows without email or with existing linked account do not create a second account (reported as skip/warning per row).  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_provisioning.py -q`
7. **AC-B13-7 (invite-link CSV audited):** Commit/provisioning result includes invite metadata count; an Admin-only authenticated endpoint returns a one-time downloadable CSV of invite links for the batch (redacted after download/TTL per implementation) and writes an audit event (`user.invite` / provisioning action) without logging plaintext tokens.  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_invite_csv.py -q`
8. **AC-B13-8 (RBAC/safety):** `users` import type is Admin-only (Analyst 403); ESS has no access. No plaintext password/token appears in DB, logs, or API responses. Templates for all in-scope types validate clean through dry-run.  
   *Check:* `pytest backend/libreschedule/tests/integration/test_import_adapters_rbac.py -q` and `test_templates.py -k b13` (or equivalent)
9. **AC-B13-9 (deterministic errors):** Error CSV/row errors use stable codes (`missing_required`, `bad_date`, `bad_enum`, `bad_number`, `unknown_*`, `dup_key`, `overlap`, `contract_violation`, `payroll_columns_not_supported`, `deactivate_missing_unsupported`).  
   *Check:* asserted in adapter validation tests (AC-B13-3/4/5).

## Non-goals
- No `demand_history` or `attendance` adapter delivery (B14 / post-MVP) beyond a clear unsupported response.
- No HRIS/IdP connector, no email sending, no password import/generation in plaintext.
- No payroll/money fields, no Manager role, no new import wizard UI redesign (B12 UI reused).
- No auto-creation of roles, users (except explicit provisioning flow), or time-off types.
- No hard delete of workforce/org records; no cross-tenant behavior.

## Interfaces / data
- **Code:** extend `backend/libreschedule/services/imports.py` adapter registry (`ADAPTERS` / `ImportAdapter`) with per-type adapters; reuse B12 parse/map/validate/dry-run/commit/job handlers.
- **APIs (existing):** `/api/v1/imports/*` (B12) — commit gains `options.deactivate_missing` (bool, default false) and returns provisioning summary; new Admin-only invite-link download endpoint for batch (e.g. `GET /api/v1/imports/{id}/invites.csv`, audited, one-time/TTL) — exact path finalized in implementation but must be Admin-only + audited.
- **Data:** no new tables expected; uses `import_batches/options/result`, `import_rows`, `users`, `user_tokens` (kind `invite`, 7-day expiry, hashed), `audit_log`, workforce/availability/time-off tables from B05/B06/B08/B09.
- **Audit:** import commit/provisioning emits existing `import.commit` plus `user.invite`/`user.create` as applicable; invite CSV download audited; secrets/tokens redacted.
- **Compatibility:** additive; B12 batches remain valid; unknown/unsupported types return stable 4xx.

## Test plan
Commands the validator must run (plus CI defaults):
- `cd /Users/srinivas/LLM/LibreSchedule/backend && pytest -q libreschedule/tests/unit/test_import_adapters_registry.py libreschedule/tests/unit/test_import_payroll_rejected.py`
- `cd /Users/srinivas/LLM/LibreSchedule/backend && pytest -q libreschedule/tests/integration/test_import_adapters_upsert.py libreschedule/tests/integration/test_import_adapters_validation.py libreschedule/tests/integration/test_import_deactivate_missing.py libreschedule/tests/integration/test_import_provisioning.py libreschedule/tests/integration/test_import_invite_csv.py libreschedule/tests/integration/test_import_adapters_rbac.py`
- `cd /Users/srinivas/LLM/LibreSchedule/backend && pytest -q libreschedule/tests/integration/test_templates.py` (all in-scope templates round-trip clean)
- `cd /Users/srinivas/LLM/LibreSchedule && make api-check` (if endpoint added/changed)
- `cd /Users/srinivas/LLM/LibreSchedule/backend && pytest -q` (regression; includes B12/AC-10/AC-11 foundation tests)

New tests must cover: per-type upsert/no-dup, dependency errors, deactivate_missing employees/teams only, payroll rejection, provisioning creates hashed invite token + no plaintext, invite CSV audited/Admin-only, users import Admin-only.

## Risk tier
**2 (normal).** Data-writing import commit; provisioning creates auth-bearing invite tokens (security-sensitive) but is reversible/auditable and constrained by existing auth/RBAC/audit rules. No irreversible migration.

## Rollback
Revert the PR (code-only). No schema migration expected. Any committed import data/provisioned users are normal DB rows auditable and correctable via Admin UI; invite tokens can be revoked/expire (7 days). Do not roll back by deleting audit rows.

## Open decisions
1. **`demand_history` / `attendance` ownership:** B13 plan text says “all 16 import types” but B14 owns `demand_history` adapter and owner decision marks attendance post-MVP. Proposed: B13 ships the 14 types listed here; `demand_history` lands in B14; `attendance` returns stable `unsupported_type`/post-MVP error until explicitly scheduled. Needs lead confirmation.
2. **Invite-link CSV delivery shape:** foundation allows “returned in the batch result” and also “download a single CSV…” (audited). Proposed: batch result returns count + one-time Admin-only download endpoint (`GET /api/v1/imports/{id}/invites.csv`) that emits CSV once and is audited; no plaintext tokens in normal batch JSON. Needs lead confirmation.
