# Deploy scripts

Single-host Docker Compose deployment helpers for LibreSchedule. Full
instructions live in [docs/install.md](../docs/install.md),
[docs/upgrade.md](../docs/upgrade.md), [docs/backup-restore.md](../docs/backup-restore.md),
and [docs/runbook.md](../docs/runbook.md).

| Script | Purpose |
|---|---|
| `install.sh` | Clean single-VM install: preflight, `.env` (0600, random secrets), online build or `--offline` bundle, health wait, optional backup cron |
| `init-admin.sh` | Create the first Admin via the `api` container; one-time password printed once (or written to a 0600 `--password-file`) |
| `offline-bundle.sh` | Build `.tar.gz` offline bundle (`images.tar`, `manifest.json`, `SHA256SUMS`) for API/web/postgres/caddy images |
| `load-offline.sh` | Verify manifest/SHA256SUMS and `docker load` an offline bundle (no network) |
| `upgrade.sh` | Mandatory pre-upgrade backup (unless `--skip-backup`), optional `--pull`, `--tag`, or `--offline` bundle upgrade, health wait, rollback instructions |
| `backup.sh` | DB custom dump + uploads archive + manifest + checksums, with retention pruning |
| `restore.sh` | Checksum/manifest verified restore (refuses non-empty DB unless `--force --confirm-restore <dir>`) |
| `config-apply.sh` | Headless declarative config apply (`--file`, `--dry-run`) |
| `test-install.sh` | Fast local smoke checks (syntax, `--help`, error paths, dry-runs, YAML, bundle validation) + optional `RUN_LIVE_INSTALL=1` compose smoke |
| `auto-deploy.sh` | Optional reference-VPS git pull + compose deploy |
| `updater.sh` | Entrypoint for the optional portal-triggered host updater |

Compose command shape:

```bash
docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml
# add -f deploy/docker-compose.tls.yml when TLS_MODE=internal (install.sh --tls internal)
```

`docker-compose.tls.yml` + `Caddyfile.lan-tls` are additive: the default stack
(`Caddyfile`, HTTP on `WEB_PORT`) is unchanged.
