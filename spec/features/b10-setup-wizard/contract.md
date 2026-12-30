# Feature: B10 — First-run setup wizard, declarative config, presets

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11)**
**Slice:** B10 (NEW, A26/A29/A30; foundation sign-off amendment 2026-12-30)
**Depends on:** B02 (auth/RBAC/audit), B05 (org config entities), B06 (workforce), B07 (holidays/settings)

## Behavior
- On a fresh install with no organisation configured, an authenticated Admin can complete a first-run setup wizard and reach a working org in under 15 minutes (A30). The wizard is the in-app path after `init-admin.sh` bootstrap + forced password change (AD-22); it does not replace CLI bootstrap.
- Wizard steps (resumable, back/next, per-step validation): (1) Org info (name, default timezone, workweek) → (2) Site (code, name, IANA timezone, address) → (3) Teams & job roles → (4) Shift blocks & shift templates → (5) Preset selection (Office Mon–Fri / 24/7 shift ops / Retail 7-day) with preview → (6) Admin account (edit current Admin display name only; no password shown/imported; other admins via B03) → (7) Review & finish. "Skip and configure later" sets `setup_completed=true` and exits to Dashboard.
- Org-configured gate: configured = `settings.org.setup_completed` is true OR sites count > 0. Wizard runs when not configured. Skip sets `setup_completed=true`. Admin can re-open wizard from settings (idempotent apply); when already configured, apply is idempotent/no-op and does not create a second org. Finish sets `settings.org.setup_completed=true` (audited) and offers config export.
- Declarative config: Admin can export the current org configuration as a versioned JSON file (`libreschedule-config.v1`), and apply a config file (JSON or YAML) via UI (dry-run diff → confirm apply) or headless CLI. Apply is idempotent: re-applying an unchanged file produces no data changes and no duplicate rows; both the dry-run/apply attempt and outcome are audited. Config covers org settings, sites, teams, job roles, skills, shift blocks, shift templates, shift patterns/slots, holidays, and policy/settings keys owned by B05/B07 (no users, passwords, tokens, employees, or audit rows).
- Presets (bundled, versioned): Office Mon–Fri (1 site-ready 5-day day-shift pattern), 24/7 shift ops (AM/PM/Night blocks + rotating pattern), Retail 7-day (coverage-oriented day/evening pattern). Applying a preset creates only missing config entities (idempotent) and never deletes existing data.
- Headless: `deploy/config-apply.sh --file <path> [--dry-run]` (or equivalent `python -m libreschedule.cli config apply`) applies config against a running stack using an Admin API token/session bootstrap path documented for operators; exits non-zero on validation errors; prints a machine-readable summary (created/updated/skipped/errors).

## Acceptance criteria
1. **AC-B10-1 (wizard E2E):** On an empty DB with one bootstrapped Admin, Admin signs in, completes forced password change, completes GEN-02 wizard (using any preset), and lands on a Dashboard showing a configured org (≥1 site, ≥1 team, ≥1 role, ≥1 shift template/pattern as required by preset); wizard completion is audited as `setup.wizard.complete`.
2. **AC-B10-2 (gate/idempotent):** When no org is configured, only Admin can access `/setup` wizard routes; non-Admin gets 403. After finish (or when a site already exists / `setup_completed=true`), wizard routes return 409/redirect-to-dashboard and cannot create a second org; re-submitting the final step is a no-op with the same outcome.
3. **AC-B10-3 (config export):** `GET /api/v1/config/export` (Admin only) returns a `libreschedule-config.v1` JSON document containing the configured entities/settings; response contains no secrets (`password_hash`, session/token hashes, `SESSION_SECRET`, `ENCRYPTION_KEY`) and no PII beyond org structure; export action is audited (`config.export`).
4. **AC-B10-4 (config apply idempotent):** Applying the exported config to the same environment twice succeeds; the second apply reports 0 creates/0 updates/0 deletes (skips only) and leaves DB state unchanged (row counts and relevant natural-key rows identical). Both applies are audited (`config.apply`) with summary counts and file sha256.
5. **AC-B10-5 (dry-run no mutation):** UI and CLI dry-run validate and return a diff summary (create/update/skip/error) but write no target config rows; invalid config returns stable error codes per path/field and exits non-zero in CLI.
6. **AC-B10-6 (presets valid):** Each preset (Office Mon–Fri, 24/7 shift ops, Retail 7-day) applies on an empty org and yields a valid configuration that passes B05 validation (IANA timezone, shift duration/break rules, pattern cycle 1–8, site-scoped references). Applying the same preset twice is idempotent (no duplicates).
7. **AC-B10-7 (headless):** `deploy/config-apply.sh --file <preset-or-export> --dry-run` then without `--dry-run` on a clean running stack configures the org without using the browser; command is documented and passes `--help`.
8. **AC-B10-8 (RBAC/audit):** Config export/apply endpoints require Admin (`config:export`, `config:apply`); Analyst/ESS denied (403). All wizard-complete, config export, config apply (including dry-run) actions write audit events with actor, request id, and redacted before/after summary.

## Non-goals
- No email sending, no invite delivery (A5/Q2 unchanged).
- No import of users/passwords/tokens/employees via config (use B12/B13 import for workforce/users).
- No tenant/multi-org support; config applies to the single local org only.
- No automatic config pull from remote URLs; file path / uploaded file only.
- No OIDC/SSO setup (AD-24).
- No destructive "reset org" action; apply never deletes existing entities not present in file.
- No dark theme / mobile-native wizard (decisions 1,3).

## Interfaces / data
- **APIs (all Admin-only, `x-permission` declared):**
  - `GET /api/v1/setup/status` → `{configured: bool, setup_completed: bool, has_sites: bool}`.
  - `POST /api/v1/setup/wizard` → accepts step payload or final atomic payload `{org, site, teams[], job_roles[], shift_blocks[], shift_templates[], preset_code?, admin_profile?}`; validates, applies in one transaction, sets `setup_completed`; returns summary. Idempotent when already configured (409 `org_already_configured`).
  - `GET /api/v1/config/export?format=json` → `libreschedule-config.v1` JSON (download).
  - `POST /api/v1/config/validate` → dry-run diff summary (no mutation); accepts JSON/YAML body or multipart file.
  - `POST /api/v1/config/apply` → apply (idempotent upsert by natural keys); requires `Idempotency-Key`; returns summary `{created, updated, skipped, errors[], sha256}`.
  - `GET /api/v1/config/presets` → list preset metadata; `GET /api/v1/config/presets/{code}` → preset document.
- **Config schema (v1, versioned):** top-level `version: "libreschedule-config.v1"`, `exported_at`, `org`, `settings` (allowlisted keys: `org`, `schedule.defaults`, `forecast.defaults`, `overtime.rules`), `sites[]`, `teams[]`, `job_roles[]`, `skills[]`, `shift_blocks[]`, `shift_templates[]`, `shift_patterns[]` (with `slots[]`), `holidays[]`. Unknown keys = warning; unknown version = error. Natural-key upsert matches B13 rules (codes per scope).
- **Data/settings:** uses existing tables (B05/B06/B07); adds no new business table. Adds `settings` key `org.setup_completed` (bool) and `org.setup_completed_at`. Preset files stored as packaged static assets under `backend/libreschedule/presets/` (or `deploy/presets/`) and covered by tests.
- **Audit:** `setup.wizard.complete`, `config.export`, `config.validate`, `config.apply` (summary only; no secrets; includes sha256, counts, actor).
- **RBAC:** Admin Full (`setup:*`, `config:export/apply`); Analyst/ESS denied. Matrix test fixture updated.
- **Frontend:** GEN-02 wizard (stepper, resumable local draft in browser storage until commit), preset picker with preview, config export button (ADM-13/Dashboard), config import (ADM-13) with dry-run diff and explicit confirm, CLI doc link. Uses generated API client only.

## Test plan
- `backend/libreschedule/tests/integration/test_setup_wizard.py` — wizard E2E on empty DB, gate/403/409, idempotent re-submit, audit event.
- `backend/libreschedule/tests/integration/test_config_apply.py` — export→apply twice no-op, dry-run no mutation, invalid schema errors, natural-key upsert, no secrets in export.
- `backend/libreschedule/tests/integration/test_presets.py` — each preset applies cleanly, validates, idempotent re-apply.
- `backend/libreschedule/tests/integration/test_rbac_matrix.py` — matrix rows for setup/config endpoints (Admin allow, Analyst/ESS deny).
- `frontend` Vitest/RTL: wizard stepper render/validation/navigation, preset selection, config import dry-run diff/confirm.
- `deploy/test-config-apply.sh` (or CI job step): headless `config apply --file` dry-run then apply on clean compose stack; `--help` exits 0.
- `make api-check` / OpenAPI diff green; `scripts/check_docs.sh` covers new CLI/doc commands.
- UAT (G4): Admin completes wizard on QA empty/reset DB within 15 minutes using a preset; exports config; re-applies (no-op); applies via CLI.

## Risk tier
**Tier 2 (normal).** Config apply mutates org configuration but is transactional, idempotent by natural key, dry-run-first, audited, and Admin-only. No irreversible data deletion; no schema migration beyond settings usage.

## Rollback
- Revert PR; no migration to roll back (settings keys are data, not schema).
- If a bad config was applied, re-apply a prior exported config (upsert-only, no deletes) or restore DB backup (B11). Wizard `setup_completed` can be cleared only by Admin DB/scripted action documented in runbook (not UI).

## Owner decisions (resolved)
1. **Wizard "Admin account" step scope (RESOLVED):** Step 6 edits the current Admin only (display name/confirm). No creating additional Admin users in wizard; other admins are managed via B03.
2. **"Org configured" gate (RESOLVED):** Configured = `setup_completed` setting true OR sites count > 0. Wizard runs when not configured. Skip sets `setup_completed=true`. Admin can re-open from settings (idempotent apply).