# LibreSchedule documentation

LibreSchedule (OpenSchedule) is a self-hosted workforce scheduling platform for
fixed-shift teams: demand forecasting, constraint-based scheduling, employee
self-service (ESS), reporting, approvals, automation, and admin operations in
one single-VM Docker Compose install.

## Start here

| Guide | What it covers |
|---|---|
| [Install](install.md) | Single-VM Linux install (online and offline), sizing profiles, LAN-first defaults, internal TLS / external TLS proxy, first admin, backup cron |
| [Quickstart](quickstart.md) | Local development with Docker Compose, backend/frontend dev servers, tests, lint, sample data |
| [Upgrade](upgrade.md) | Pre-upgrade backup, online/tagged/offline upgrades, migrations, rollback and restore |
| [Backup and restore](backup-restore.md) | Backup contents, CLI and Admin UI workflows, restore safety, restore drills |
| [Runbook](runbook.md) | Health checks, logs, migrations, restore drill, secret rotation, retention, troubleshooting |
| [Admin guide](admin-guide.md) | Roles, setup wizard, imports, forecast, schedules, automation, approvals, backups, compliance |
| [User guide (ESS)](user-guide.md) | My schedule, availability, time-off, swaps, notifications, profile, PWA/mobile use |
| [API guide](api.md) | OpenAPI contract, authentication, CSRF, errors, pagination, RBAC, health endpoints |

## Other references

| Document | What it covers |
|---|---|
| [Sample data](sample-data.md) | Demo seeder (`libreschedule.sample_data`) and validation workforce loader |
| [Advanced schedule editor](advanced-schedule-editor.md) | Draft editor, locks, undo/redo, audit and rollback |
| [Auto-deploy](auto-deploy.md) | Optional scripted deploy on the reference VPS |
| [Portal-triggered update](ops-portal-update.md) | Optional host updater service (disabled by default) |
| [Glossary](glossary.md) | Shared product vocabulary |
| [Domain workflows](domain/workflows.md) | How scheduling work happens today |
| [Release notes](releases/v0.6.0.md) | Release highlights |
| [Planning documents](plan/README.md) | Project brief, decisions, build plan, UX notes |
| [Marketing and SEO](marketing/README.md) | Positioning, content, launch and deploy verification |

## Defaults worth knowing

- **Single VM, one company.** Docker Compose runs `postgres`, one-shot `migrate`,
  `api`, `worker`, and `web` (Caddy + built SPA). Only `web` publishes a host port.
- **LAN-first.** `deploy/install.sh` serves HTTP on port `8080` by default.
  Optional internal TLS (`--tls internal`) uses Caddy's local CA; an external
  TLS proxy / ACME certificate in front of port `8080` is also supported.
- **No telemetry.** There is no analytics or usage telemetry. Outbound traffic is
  limited to the version-only update check (disable with `UPDATE_CHECK_ENABLED=false`
  or the Admin setting) and optional features you explicitly configure (SMTP,
  portal analytics, portal-triggered updater).
- **No default credentials.** `.env` is written with mode `0600` and random
  secrets; `deploy/init-admin.sh` creates the first Admin with a one-time
  password and forces a change at first login.
- **Forward-only migrations.** Upgrades back up first; rollback restores the
  pre-upgrade backup and previous images.
