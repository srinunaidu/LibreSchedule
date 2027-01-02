# Upgrade and rollback

`deploy/upgrade.sh` upgrades a single-host LibreSchedule install. It always
takes a pre-upgrade backup first (unless `--skip-backup` is explicit), updates
code/images, lets the one-shot `migrate` container apply Alembic migrations,
starts the stack, waits for `/healthz` and `/readyz`, and prints rollback
instructions. It never prints env contents.

## What an upgrade does

1. **Preflight**: checks `docker`, `docker compose`, `curl`, the env file, the
   compose file (and the TLS override when `TLS_MODE=internal`).
2. **Backup-or-refuse**: runs `deploy/backup.sh` inside the `api` container (or
   a one-off `api` container if the stack is not running) using the existing
   `backups` volume. If the backup fails, the upgrade stops before changing
   anything. `--skip-backup` is the only way to bypass this.
3. **Optional git update** (`--pull` only): checks for a clean working tree,
   then `git fetch --prune` + `git pull --ff-only`. Without `--pull`, git is
   never touched, so offline/no-git hosts work.
4. **Update images**:
   - default (online checkout): `docker compose pull` (best effort for
     local-only builds) then `docker compose ... up -d --build`;
   - `--tag <tag>`: retags `API_IMAGE`/`WEB_IMAGE` with `<tag>`, pulls `api` and
     `web` (pinned image tags/digests in `.env` are honoured), then
     `up -d --no-build`;
   - `--offline <bundle.tar.gz>`: verifies and loads the bundle via
     `deploy/load-offline.sh`, verifies all compose images are present, then
     `up -d --no-build` (no network).
5. **Migrations**: Compose starts the one-shot `migrate` service
   (`alembic upgrade head`) before `api`/`worker`; migrations are forward-only.
6. **Post-check**: waits for `/healthz` and `/readyz` on the web gateway (TLS
   internal uses `https://127.0.0.1:${TLS_PORT}` with `-k`).
7. **Rollback instructions** are printed (also on a health-check failure).

## Usage

```bash
# Online checkout upgrade (git pull is opt-in)
./deploy/upgrade.sh --env-file .env --pull

# Upgrade to a pinned release image tag (after updating the checkout if needed)
./deploy/upgrade.sh --env-file .env --tag v1.0.0

# Offline host: build bundle on a connected machine first
#   ./deploy/offline-bundle.sh --build --output libreschedule-offline-v1.0.0.tar.gz
./deploy/upgrade.sh --env-file .env --offline ./libreschedule-offline-v1.0.0.tar.gz

# Preview the plan only
./deploy/upgrade.sh --env-file .env --dry-run
```

### Options

| Flag | Meaning |
|---|---|
| `--env-file <path>` | Compose env file (default `<app-dir>/.env`) |
| `--project <name>` | Compose project name (default `libreschedule`) |
| `--compose-file <path>` | Compose file (default `<app-dir>/deploy/docker-compose.yml`) |
| `--app-dir <path>` | App/repo directory (default: repo root of the script) |
| `--tag <tag>` | Use image tag `<tag>` for `API_IMAGE`/`WEB_IMAGE`; pulls then `up -d --no-build` |
| `--pull` | Run `git fetch` + `git pull --ff-only` (clean tree required); off by default |
| `--offline <bundle.tar.gz>` | Load a prebuilt offline bundle; `up -d --no-build`; no git/network |
| `--skip-backup` | Explicitly skip the mandatory pre-upgrade backup (not recommended) |
| `--backup-retention-days <N>` | Passed to `backup.sh` (default from `BACKUP_RETENTION_DAYS` or `30`) |
| `--tls off\|internal` | Override TLS mode (default read from `TLS_MODE` in env; `internal` adds `deploy/docker-compose.tls.yml`) |
| `--health-timeout <sec>` | Health wait timeout (default `180`) |
| `--dry-run` | Preflight + print planned commands; no backup, writes, pulls, or starts |
| `-h`, `--help` | Show help |

`--offline` cannot be combined with `--pull` or `--tag`.

## Offline update bundles

On a connected machine with the target checkout and images built:

```bash
./deploy/offline-bundle.sh --build --output libreschedule-offline-v1.0.0.tar.gz
# or, when images for the target revision already exist locally:
./deploy/offline-bundle.sh --images-from-compose --output libreschedule-offline-v1.0.0.tar.gz
```

The bundle contains `images.tar` (API, web, postgres, caddy images),
`manifest.json` (git sha, version, created_at, image names/digests, image tar
sha256), and `SHA256SUMS`. On the target host:

```bash
sha256sum libreschedule-offline-v1.0.0.tar.gz   # verify transfer checksum
./deploy/upgrade.sh --env-file .env --offline ./libreschedule-offline-v1.0.0.tar.gz
```

The host updates the repository checkout separately (for example copy/untar
the release source or `git checkout` the release tag). The offline bundle
supplies images only; it is verified and loaded with `docker load`, then the
stack starts with `--no-build`. Image tags in the bundle must match
`API_IMAGE`/`WEB_IMAGE` in `.env` (defaults `libreschedule-api:local` and
`libreschedule-web:local`).

## Rollback

Migrations are forward-only (no downgrades). Supported rollback is restoring
the pre-upgrade backup and returning to the previous images/code:

1. Restore the pre-upgrade backup (this replaces DB + uploads):

   ```bash
   COMPOSE="docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml"
   $COMPOSE up -d postgres
   $COMPOSE run --rm --no-deps -T --entrypoint bash api \
     /app/deploy/restore.sh /app/backups/<backup-ts> --force --confirm-restore /app/backups/<backup-ts>
   ```

   If `--tls internal` is used, add `-f deploy/docker-compose.tls.yml`. The
   backup id/timestamp is printed by `upgrade.sh` (it is the
   `/app/backups/<UTC-ts>` directory created before the upgrade). You can also
   restore with host-side `deploy/restore.sh` after copying the backup out of
   the `backups` volume; see [backup-restore.md](backup-restore.md).

2. Return code/images to the previous release:
   - if `--pull` was used: `git checkout` the previous commit/tag printed by
     `upgrade.sh`;
   - restore previous `API_IMAGE`/`WEB_IMAGE` pins in `.env`;
   - start the previous stack: `$COMPOSE up -d --no-build` (or `--build` for
     local source builds).
3. Verify `/healthz` and `/readyz` (and sign in).

`upgrade.sh` prints these steps with the concrete backup path and previous git
sha after every successful upgrade (and if the post-upgrade health check
fails). If `--skip-backup` was used, rollback depends on the latest backup you
already have; that is why skipping is discouraged.

## Notes and limits

- **Migrations**: forward-only. `/readyz` returns 503 while the schema is not
  at the Alembic head; Compose runs `migrate` before starting `api`/`worker`.
- **Internal TLS**: `TLS_MODE=internal` (written by `install.sh --tls internal`)
  automatically adds `deploy/docker-compose.tls.yml`; override with `--tls off`
  if you moved TLS to an external proxy.
- **Single replica**: the API rate limiters are in-process; keep one `api`
  replica as documented.
- **Post-upgrade verification**: run `bash deploy/test-install.sh` locally in
  the updated checkout, and check `/readyz`, sign-in, and the System Status
  page. For the optional portal updater, see [ops-portal-update.md](ops-portal-update.md).
- **Backup before every upgrade**: `--dry-run` shows the exact backup command;
  the default retention for backups in `backup.sh` is 30 days
  (`BACKUP_RETENTION_DAYS`), or pass `--backup-retention-days 7` if you prefer a
  7-day rolling window.
