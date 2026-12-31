# Feature: B11 — Ops admin

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11)**
**Fulfills:** build-plan B11 (F#19); foundation F#19/AC-22 and Owner amendments (2026-12-30).
**Depends on:** B01 (scaffold/health), B02 (auth/RBAC/audit), B04 (jobs/worker).

## Owner decisions (2026-12-30)
1. **Backup download is per-file only** (no bundled archive). `GET /api/v1/backups/{id}/download?file=...` serves individual files (`db.dump`, `uploads.tar.zst`, `manifest.json`).
2. **Analyst may see update-check summary via `/system/status` (read-only)** while trigger/opt-out remain Admin-only. `/system/update-check` GET is Admin+Analyst read (read-only summary); POST trigger is Admin-only. Opt-out (`settings.update_check` / toggle) is Admin-only.

## Behavior
Admin can run and download local backups, view restore instructions, see update status, browse/export the audit log, and inspect system health. Analyst can read system status and the scoped audit log (no export of out-of-scope actions, no ops actions). No in-UI restore or in-UI upgrade execution.

## Acceptance criteria
1. **AC-B11-1 (backup script):** `deploy/backup.sh` produces `backups/<UTC-ts>/db.dump` (`pg_dump -Fc`), `uploads.tar.zst`, `manifest.json` (app version, DB revision, created_at UTC, row-count summary, file list) and `.sha256` checksums; it exits non-zero on any step failure and prunes backups older than `BACKUP_RETENTION_DAYS`.
2. **AC-B11-2 (backup job/UI):** `POST /api/v1/backups` (Admin) enqueues a `backup` job (`kind=backup`, idempotent while one is queued/running); `GET /api/v1/backups` lists backup dirs newest-first with timestamp, size, checksum status (verified against `.sha256`), and contents; `GET /api/v1/backups/{id}/download?file=db.dump|uploads.tar.zst|manifest.json` streams the requested file (authenticated, Admin-only). UI (ADM-16) shows list, "Back up now" with job progress, download actions, and restore instructions (CLI). Backup create/download audited (`backup.create`, `backup.download`).
3. **AC-B11-3 (restore CLI safety):** `deploy/restore.sh <dir>` refuses when target DB is non-empty unless `--force` is explicit; with `--force` it requires a fresh pre-restore backup path/confirmation flag per script usage. On success it restores dump, restores uploads, verifies manifest row counts and migrated revision, and prints the revision. No web endpoint mutates/restore data.
4. **AC-B11-4 (update check):** A scheduled/manual update check job queries `https://api.github.com/repos/<repo>/releases/latest` (URL from config, default `srinunaidu/LibreSchedule`) with 5s timeout, stores `{latest, current, checked_at, compare_url, status, error}` in `settings.update_check`; it sends no version/install telemetry, downloads nothing, executes nothing. `POST /api/v1/system/update-check` (Admin) triggers a check; `GET /api/v1/system/update-check` returns cached status. When `UPDATE_CHECK_ENABLED=false` (or setting disabled) the job/endpoint records "disabled" and makes no outbound call. Admin-only UI (ADM-18) shows current/latest/checked-at/compare link and opt-out toggle (audited `settings.update`); failures render "could not check" with no stack trace.
5. **AC-B11-5 (audit log viewer):** `GET /api/v1/audit-log` supports filters `actor_user_id`, `action`, `resource_type`, `resource_id`, `from`, `to` and cursor/page pagination (max 100). Admin may read/export all actions; Analyst may read only workforce/schedule/import/forecast actions (server-side scope filter; out-of-scope rows never returned). `GET /api/v1/audit-log/export` (CSV, same filters) is Admin-only. UI (ADM-17) shows filterable table with expandable before/after diff (secrets redacted) and export (Admin). Audit log remains append-only (no update/delete endpoints). Mutating-route 403s continue to be audited (foundation AC-7).
   - **Implementation note:** implemented as existing `/api/v1/audit` (and `/api/v1/audit/export`) endpoints; behavior matches this AC.
6. **AC-B11-6 (system status):** `GET /api/v1/system/status` (Admin, Analyst) returns: api version/git sha, DB reachable + migration head vs current revision, worker heartbeat age/healthy, queue counts by status (`queued/running/failed/cancelled`), last backup time/result, update-check summary. No secrets/connection strings. UI (ADM-19) shows service cards (api, worker, web, postgres), migration revision, heartbeat age, queue counts, version; refresh + failed-jobs link to `/jobs?status=failed`; auto-refresh (poll, no WebSocket).
7. **AC-B11-7 (RBAC/security):** All `/api/v1/backups*` and `/api/v1/system/update-check` POST are Admin-only; `GET /api/v1/system/status` and `GET /api/v1/system/update-check` are Admin+Analyst read; audit-log read is Admin+Analyst scoped per AC-B11-5; audit export is Admin-only. ESS receives 403 on all ops endpoints. Routes declare `x-permission`; CSRF required on mutating ops. No endpoint exposes secrets, tokens, password hashes, or connection strings.

## Non-goals
- No in-UI restore, no remote/object-store backup target, no encryption-at-rest management (v1 local disk/NAS mount only per Q8 default).
- No in-UI one-click upgrade/download/exec (script-driven only; AD-20).
- No email/webhook alert delivery; no telemetry/analytics.
- No editing or deleting audit log rows.
- No log streaming UI (stdout/compose logs remain operator concern).

## Interfaces / data
- **Scripts:** `deploy/backup.sh`, `deploy/restore.sh` (CLI; documented in `docs/backup-restore.md`). Backup layout as AC-B11-1.
- **Jobs:** `backup` (scope_key `backup:manual|backup:scheduled`, idempotent per active scope), `update_check` (scope_key `system:update_check`, scheduled daily + manual). Both use B04 runner/retry/heartbeat/cancel/progress.
- **Settings keys (existing):** `backup` (`retention_days`, optional `path`), `update_check` (`enabled`, `latest`, `current`, `checked_at`, `compare_url`, `last_error`). Env: `BACKUP_RETENTION_DAYS`, `UPDATE_CHECK_ENABLED`, `LIBRESCHEDULE_IMAGE_TAG`/version.
- **APIs (all under `/api/v1`, OpenAPI-updated):** `POST/GET /backups`, `GET /backups/{id}`, `GET /backups/{id}/download`; `GET /system/status`; `GET/POST /system/update-check`; `GET /audit-log`, `GET /audit-log/export`. Error schema RFC 7807.
- **Audit events:** `backup.create`, `backup.download`, `backup.restore` (CLI-emitted note recorded when restore script invoked via documented operator flow / audit entry created by admin action is N/A for pure CLI; script logs + manifest are evidence), `update_check.run`, `settings.update` (opt-out). Existing mutation 403 audit remains.
- **RBAC/resource map:** `backups:create/read/download` (Admin); `update_check:read/run` (Admin; read also Analyst? see Open decisions — default Admin-only per matrix, status surfaced via system status for Analyst); `system:read` (Admin, Analyst); `audit_log:read` (Admin all, Analyst scoped), `audit_log:export` (Admin).
- **UI:** ADM-16 Backups, ADM-17 Audit log, ADM-18 Update check, ADM-19 System status; Admin dashboard update banner (Admin only).

## Test plan
- `deploy/test_restore_drill.sh` (CI/compose): run backup.sh against seeded DB, wipe to clean volumes, restore.sh, assert manifest row counts + Alembic revision match.
- `backend/tests/integration/test_backups.py`: backup job creates manifest/checksums; list/download authz; Admin-only enforcement; checksum status reported; retention pruning removes only expired dirs.
- `backend/tests/integration/test_update_check.py`: mocked GitHub 200 stores latest/checked_at/compare_url; disabled flag => no outbound HTTP; timeout at 5s => failure recorded, no exception leak; no download/exec paths invoked.
- `backend/tests/integration/test_audit_log.py`: filter/pagination; Analyst receives only scoped actions and cannot export; Admin export CSV columns stable; append-only (no PUT/PATCH/DELETE routes).
- `backend/tests/integration/test_system_status.py`: reports migration head/heartbeat/queue counts; no secrets in payload; Admin+Analyst 200, ESS 403.
- `backend/tests/integration/test_rbac_matrix.py`: ops routes matrix assertions incl. ESS 403.
- `make api-check` / OpenAPI diff clean; `scripts/check_docs.sh` covers `docs/backup-restore.md`.

## Risk tier
**2 (normal).** Backup/restore touches data durability but restore is CLI-only with explicit safety guards; no destructive in-UI path.

## Rollback
Revert the PR (migration-free feature). Disable scheduled backup/update-check cron/jobs; remove backup/update-check routes from UI. Existing backups remain on disk; no data migration to reverse.

## Open decisions
1. **Backup download granularity:** contract proposes per-file download (`db.dump`, `uploads.tar.zst`, `manifest.json`) matching ADM-16 "download" action; confirm if a single bundled archive download is also required.
2. **Analyst visibility of update-check:** foundation matrix gives `update_check` R+run to Admin only but gives `system health/version` R to Analyst. Contract exposes version/update summary inside `/system/status` to Analyst (read-only) while keeping trigger/opt-out Admin-only — confirm this split is acceptable.