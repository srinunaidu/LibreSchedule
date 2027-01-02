# Admin guide

This guide covers the Admin-facing setup and operation of LibreSchedule. For
installation, upgrades, backups, and incident procedures see
[install.md](install.md), [upgrade.md](upgrade.md),
[backup-restore.md](backup-restore.md), and [runbook.md](runbook.md).

## Roles and access

Permissions are code-defined per route (`x-permission` in the OpenAPI spec);
roles are stored in the `roles` table. Seeded roles:

| Role | Typical use | Highlights |
|---|---|---|
| **Admin** | System owner / scheduler administrator | Full access: setup, users, imports, org configuration, schedules/approvals, backups, automation, compliance, audit, settings, system status, update check |
| **Manager** | Site/team schedule owner (optional, scoped) | Advanced schedule editor, submit drafts for approval, operational planning; may be restricted to allowed sites/teams via manager scopes (`GET/PUT /api/v1/users/{id}/scopes`) |
| **Analyst** | Planner / scheduler | Workforce, org read, availability/time-off, demand, forecast, schedules, reports, approvals, automation, audit read, system status; org deletes/settings writes are Admin-only |
| **ESS** (Employee Self-Service) | Every associate | Own published schedule, own availability, own time-off, swaps/giveaways/open-shift claims, notifications, own profile — never drafts or other employees' data |

Admins manage users in **Users**: create users, assign roles, link an employee
record for ESS, reset passwords, issue one-time invite/reset links, activate or
deactivate accounts, and bulk actions (activate/deactivate/set role). Changes
are audited; disabling or resetting revokes active sessions. The **Admin
center** shows the permission matrix and compliance tools.

## First-run setup

1. Run `deploy/init-admin.sh --email <admin-email> --name "<name>"`. It prints a
   strong one-time password once (or writes it to a `0600` file with
   `--password-file`); the account is active, role `admin`, with
   `must_change_password=true`.
2. Sign in and change the password when prompted.
3. Complete the setup wizard at `/setup`:
   - organisation profile and default timezone/workweek;
   - first site (name/code/IANA timezone);
   - teams, job roles, skills, shift blocks, shift templates, and fixed shift
     patterns;
   - starting preset: `office-mon-fri` (Mon–Fri day shift),
     `24x7-shift-ops` (AM/PM/Night 3-week rotation), or `retail-7day` (7-day
     day/evening shifts);
   - review and finish. You can skip and resume later; all configuration stays
     editable in the UI.
4. After setup, the wizard offers a declarative config export. Config files are
   versioned JSON/YAML with a SHA-256; applying is idempotent and audited
   (`config.apply`). Admins can export/apply via `/api/v1/config/*` or the setup
   screen; headless apply uses `deploy/config-apply.sh --file <config>` on a host
   with the backend environment, or
   `docker compose ... exec -T api python -m libreschedule.setup apply --file /app/data/<config>`
   (run with `--dry-run` first).

## Organisation configuration

Configure from the navigation:

- **Sites**: site code, name, IANA timezone, address.
- **Teams** and **Job roles & skills**: team belongs to one site; job roles and
  skills are used by patterns, demand, and scheduling constraints.
- **Shift blocks / templates / patterns**: shift blocks define local wall-clock
  windows; templates reference a block and required skill; fixed shift patterns
  define a repeating cycle (weeks × weekdays) of templates/off-days. Cross-
  midnight shifts and DST are handled in the site's timezone.
- **Holidays**: per-site holiday calendar; shown on demand and schedule views.
- **Workforce / Associates**: employee registry with skills, pattern
  assignments (effective-dated, overlap rejected), archive semantics, search.
- **Settings**: org, workweek, schedule defaults/constraints, solver defaults,
  demand/forecast defaults, automation/report defaults, overtime rules,
  update-check toggle, backup settings, runtime controls (maintenance mode,
  imports/swaps/exports/portal-update toggles), compliance settings. Settings
  writes are audited (`settings.update`).

## Imports

**Admin > Imports** (and `/api/v1/imports`) imports CSV (UTF-8, BOM ok) and XLSX
(first sheet, single header row) up to 50 MB:

1. Upload file → choose import type → map columns (auto-suggested; saved
   mapping templates are stored locally for reuse).
2. Validate → dry-run preview (create/update/skip/error counts; blocking unless
   explicit partial commit) → commit atomically → summary + error CSV
   (`row_number,column,code,message`). Templates are downloadable as CSV/XLSX.
3. Types cover org entities (sites, teams, job roles, skills, shift blocks,
   templates, patterns, pattern slots, holidays), employees, employee skills,
   pattern assignments, availability, time-off, demand history, and user
   provisioning (Admin only). Attendance import is post-MVP.
4. Natural-key dedupe makes re-imports idempotent; a file with payroll columns
   is rejected (`payroll_columns_not_supported`). Employees with
   `create_ess_account=true` and an email create an ESS user + one-time invite
   token; invite links are shown once for distribution and never contain
   passwords.
5. Import jobs run in the worker; track progress in the UI/jobs list. Raw
   uploaded files are purged after `UPLOAD_RETENTION_DAYS` (default 30 days).

See [sample-data.md](sample-data.md) for synthetic demo/validation data.

## Demand and forecasting

- **Demand**: enter or import daily headcount per team × job role × shift block;
  grid supports filters, inline edit, bulk upsert, copy-week, holiday overlay,
  and hourly intervals/templates where enabled. Demand defaults and retention
  (3 calendar years) are managed by settings/worker jobs.
- **Forecast**: run per site or all sites; choose models (registry with per-scope
  selection); view forecast vs demand, p10/p90 bands, and accuracy
  (MAE/WMAPE/bias). Overrides are edited by hand, are never overwritten by
  recompute, and are reflected in subsequent runs/reports. Forecast and demand
  jobs show progress and can be cancelled.

## Schedules

- **Lifecycle**: schedule = site × ISO week; states `draft → published → archived`;
  only one draft or published per site/week. Publishing freezes assignments for
  ESS; editing a published week creates a new draft version with `supersedes_id`;
  publishing it archives the old version. Drafts are never visible to ESS.
- **Generation**: generate/solve a site-week with OR-Tools CP-SAT honoring
  availability, approved time-off, required skills, one-shift-per-day,
  max hours, max consecutive days, and fixed patterns; shortfalls become open
  shifts. Jobs report progress and support cancel; solver defaults are in
  Settings.
- **Editing**: schedule grid for coverage, warnings, locks, undo/redo,
  autosave, open shifts, version compare; advanced schedule editor
  ([advanced-schedule-editor.md](advanced-schedule-editor.md)) adds multi-select
  bulk edit, copy day/previous week, audit chain and rollback. Manager edits can
  require Admin approval: managers submit (`pending_approval`) and Admins
  approve/reject or publish directly; bulk publish is available for ready
  schedules.
- **Publishing** notifies affected employees (in-app, optional email) and writes
  audit events (`schedule.create|generate|edit|publish|archive`).
- **Schedule audit**: append-only hash-chained `schedule_edit_audits`; Admins can
  verify the chain (`GET /api/v1/admin/schedule-audit/verify`) and roll back
  current/future draft edits (writes a new audit entry).

## Approvals, swaps, and open shifts

**Approvals** is the unified Analyst/Admin inbox for time-off requests, swaps,
giveaways, availability change requests, and open-shift management. Approve or
deny with reason (bulk time-off decisions supported); every decision is audited
and notifies the requester. Approved swaps create a new draft schedule version
without altering published data. Open shifts can be viewed, assigned, or
discarded. ESS users request swaps/claims from their portal; a target
colleague accepts and an Analyst/Admin approves per policy.

## Notifications and email

- In-app notifications are polled by the UI (default 30 s); creation hooks cover
  schedule publish/change, time-off decisions, swap state changes, report-ready,
  reminders, and alerts.
- SMTP is optional and disabled until configured (`SMTP_ENABLED=true`,
  `SMTP_HOST`, `SMTP_PORT`, credentials, `SMTP_FROM`, `SMTP_TLS` in `.env` or
  Settings). Until then email is a no-op; in-app notifications still work. Send
  a test email from Admin settings to verify.

## Automation

**Automation** (Admin/Analyst view, Admin manage) creates cron or interval
schedules in a chosen timezone with misfire policy `skip` or `run_once`, and
one-click recipe presets. Supported kinds:

`forecast.run`, `demand.generate`, `reports.export`, `schedule_audit.export`,
`notifications.digest`, `schedule.auto_publish`,
`schedule.stale_draft_cleanup`, `schedule.shift_reminders`, `alerts.evaluate`.

The worker ticks the scheduler every ~15 s. Run any schedule manually to test
it; runs, progress, and results are visible in jobs/UI. Scheduled report exports
create a download notification for the owner.

## Reports and insights

Reports include coverage, fill rate, absences, hours and overtime hours only
(no pay rates or monetary fields), and scheduled vs actual (based on approved
time-off). Filters cover site/team/date ranges; direct exports and scheduled
runs support CSV and XLSX. Analytics overview compares sites (published
schedules, assigned/open shifts, fill rate, hours, absences). Saved report
presets preserve filters for reuse in automation. Dashboards land each role on
its next question.

## Backups and restore

- **Admin > Backups**: list backups, trigger a backup job, download files, verify
  and preview a restore, and submit a restore.
- Restore is destructive: it requires maintenance mode, verified checksums,
  matching DB revision, typed confirmation (`RESTORE <backup-id>`), and the
  data-loss acknowledgement. The worker runs `deploy/restore.sh` and records
  `backup.restore`.
- CLI backups/restores and the full safety contract are in
  [backup-restore.md](backup-restore.md). Pre-upgrade backups and rollback are in
  [upgrade.md](upgrade.md).

## Compliance and audit

- **Audit log** (Admin/Analyst): filter by action/resource/date, inspect
  before/after diffs (secrets redacted), export CSV.
- **Compliance settings** (`compliance`): `audit_retention_days` (default 365,
  30–3650), `legal_hold`, `export_include_metadata`.
- **Compliance pack**: `GET /api/v1/admin/compliance/pack` downloads a JSON pack
  with counts, compliance config, schedule audit chain verification, and recent
  audit entries; the export is audited (`compliance.pack.export`).
- **Permissions matrix**: `GET /api/v1/admin/permissions/matrix` (also visible in
  Admin center) lists roles and every permission cell.
- **Account security**: Argon2id hashes, cookie sessions, CSRF on mutations,
  login rate limits and lockout, forced password change, single-use invite/reset
  tokens, append-only audit log.

## System status, updates, and optional integrations

- **System status** shows service health, migration head, worker heartbeat, queue
  state, and version (Admin/Analyst).
- **Update check** compares the current version to GitHub Releases (version-only,
  5 s timeout, daily; admin banner). Disable with `UPDATE_CHECK_ENABLED=false` or
  the `update_check.enabled` setting.
- **Portal-triggered update** is disabled by default; when configured with the
  host updater (`UPDATE_APPLY_ENABLED=true`), Admins can enqueue a tracked
  `system_update` job that calls the localhost host updater. See
  [ops-portal-update.md](ops-portal-update.md).
- **Public signup requests** (if enabled/used) appear under Admin signup
  requests for approval/rejection (`/api/v1/admin/signup-requests`); approval
  creates a user account with forced password change/invite flow.
- **Announcements**: Admin center announcements surface to users.
- **Maintenance mode**: runtime control for restore/maintenance windows; also
  exposes import/swap/export/portal-update toggles.

## PWA and offline behaviour

The web app ships a manifest and a production-only service worker. Static shell
assets are cached (cache-first) and navigations are network-first with cached
fallback. `/api/*`, `/health*`, and `/ready*` are never cached, so data and
mutations always require connectivity. The app can be installed to a device home
screen, but it is not a full offline data app. See [user-guide.md](user-guide.md).
