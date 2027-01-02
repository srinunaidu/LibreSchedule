# Documentation

This folder contains the operator, admin, user, API, and planning documentation
for LibreSchedule (OpenSchedule). Start at [index.md](index.md) for the full map.

## Core guides

- [Install](install.md) — single-VM install in under an hour, online or offline,
  sizing profiles, LAN / internal TLS, first admin, backup cron.
- [Quickstart](quickstart.md) — local Docker Compose stack and developer setup.
- [Upgrade](upgrade.md) — mandatory backup, tagged/offline upgrades, migrations,
  rollback.
- [Backup and restore](backup-restore.md) — backup format, Admin UI and CLI
  restore workflows, drills.
- [Runbook](runbook.md) — health, logs, migrations, restore drill, rotating
  secrets, retention, troubleshooting.
- [Admin guide](admin-guide.md) — roles, setup, imports, forecasting, schedules,
  automation, approvals, backups, compliance.
- [User guide](user-guide.md) — employee self-service (ESS) and PWA/offline use.
- [API guide](api.md) — OpenAPI, auth/CSRF, errors, pagination, permissions.

## Deployment scripts

| Script | Purpose |
|---|---|
| [`deploy/install.sh`](../deploy/install.sh) | Clean single-VM install; writes `.env` (0600), starts the stack, waits for health |
| [`deploy/init-admin.sh`](../deploy/init-admin.sh) | Creates the first Admin via the `api` container; prints a one-time password once |
| [`deploy/offline-bundle.sh`](../deploy/offline-bundle.sh) | Builds an offline bundle (`images.tar`, `manifest.json`, `SHA256SUMS`) |
| [`deploy/load-offline.sh`](../deploy/load-offline.sh) | Verifies and loads an offline bundle without network access |
| [`deploy/upgrade.sh`](../deploy/upgrade.sh) | Backup-first upgrade (online, `--tag`, or `--offline` bundle) with rollback instructions |
| [`deploy/backup.sh`](../deploy/backup.sh) | Creates DB + uploads backup with manifest and checksums |
| [`deploy/restore.sh`](../deploy/restore.sh) | Restores a backup (refuses non-empty DB without `--force --confirm-restore`) |
| [`deploy/config-apply.sh`](../deploy/config-apply.sh) | Applies a declarative config file headlessly (with `--dry-run`) |
| [`deploy/test-install.sh`](../deploy/test-install.sh) | Fast local smoke checks plus optional `RUN_LIVE_INSTALL=1` compose smoke |
| [`deploy/auto-deploy.sh`](../deploy/auto-deploy.sh) | VPS auto-deploy helper (optional; see [auto-deploy.md](auto-deploy.md)) |
| [`deploy/updater.sh`](../deploy/updater.sh) | Host updater entrypoint for the optional portal update (see [ops-portal-update.md](ops-portal-update.md)) |

## Conventions

- Scripts are bash (`set -euo pipefail`), print `--help`, and never print `.env`
  contents or generated secrets.
- Compose commands use `docker compose -p <project> --env-file <env> -f deploy/docker-compose.yml`;
  internal TLS adds `-f deploy/docker-compose.tls.yml`.
- `.env` is host-only, mode `0600`, and ignored by git.
- `scripts/check_docs.sh` verifies required docs, script syntax, and `--help`.
