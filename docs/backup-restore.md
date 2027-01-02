# Backup and Restore

LibreSchedule backups are local-disk artifacts managed by `deploy/backup.sh` and `deploy/restore.sh`. Admins can create, verify, preview, download, and trigger a restore from **Admin > Backups** (or the API) as well as from the CLI.

Related guides: [install.md](install.md) (backup cron during install),
[upgrade.md](upgrade.md) (mandatory pre-upgrade backup and rollback), and
[runbook.md](runbook.md) (restore drill, retention, secret rotation).

## What a backup contains

`deploy/backup.sh` creates `backups/<UTC-ts>/`:

- `db.dump` — PostgreSQL custom-format dump (`pg_dump -Fc`)
- `uploads.tar.zst` — archive of the uploads directory
- `manifest.json` — app version, DB Alembic revision, UTC timestamp, row-count summary, file list
- `SHA256SUMS` — SHA-256 checksums for backup files

The script exits non-zero on any step failure and prunes backup directories older than `BACKUP_RETENTION_DAYS` (default 30).

## Create a backup (CLI)

On the host, `backup.sh` needs `pg_dump`, `psql`, `zstd`, and `python3` (the
api/worker images include all of them):

```bash
export DATABASE_URL='postgresql://...'
./deploy/backup.sh --output-dir ./backups --uploads-dir ./uploads --retention-days 30
```

### Installed Compose stack

The `api`/`worker` containers mount `deploy/` read-only at `/app/deploy`, set
`DATABASE_URL`, and share the `backups` volume at `/app/backups` and data at
`/app/data`:

```bash
COMPOSE="docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml"
# Internal TLS installs add: -f deploy/docker-compose.tls.yml
$COMPOSE exec -T api bash /app/deploy/backup.sh --retention-days 30
```

`install.sh --with-backup-cron` adds a daily 02:00 cron line that runs this
command and logs to `backups/backup-cron.log` on the host. Copy backups
off-host periodically, for example:

```bash
$COMPOSE cp api:/app/backups/<UTC-ts> ./backups-copy/<UTC-ts>
```

Retention: `backup.sh` prunes timestamp-shaped backup directories older than
`--retention-days` / `BACKUP_RETENTION_DAYS` (default 30; pass `7` if you want a
7-day rolling window). Admin-triggered backups use the `backup.retention_days`
setting.

## Create a backup (Admin UI / API)

Admins can trigger a backup from Admin > Backups or via:

```bash
# POST /api/v1/backups (Admin, CSRF required) -> enqueues a backup job
curl -sS -X POST "$BASE/api/v1/backups" -H "X-CSRF-Token: $CSRF" -b cookies.txt
```

List backups / download a file (per-file only):

```bash
curl -sS "$BASE/api/v1/backups" -b cookies.txt
curl -sS -L "$BASE/api/v1/backups/<id>/download?file=db.dump" -b cookies.txt -o db.dump
```

## Restore (Admin workflow)

Restore is destructive. The Admin workflow is:

1. Create a fresh backup if you want a rollback point.
2. Enable **Maintenance mode** in Admin > Admin center > Runtime controls.
3. In Admin > Backups, choose **Verify & preview restore** for the target backup.
   - `GET /api/v1/backups/<id>/verify` checks required files, manifest readability, and SHA-256 checksums.
   - `GET /api/v1/backups/<id>/restore-preview` shows backup vs current DB revision, app version, row counts, warnings, and whether restore is allowed.
4. Confirm the restore by typing the exact phrase `RESTORE <backup-id>`, ticking the data-loss acknowledgement, and submitting.
   - `POST /api/v1/backups/<id>/restore` requires CSRF, Admin role, verified checksums, matching DB revision, maintenance mode, and the exact `confirm_phrase`/`confirm_backup_id` with `acknowledge_data_loss=true`.
   - The endpoint queues a high-priority single-attempt `backup_restore` job (one active restore at a time).
5. The worker rolls back its own transaction, runs `deploy/restore.sh <backup-dir> --force --confirm-restore <backup-dir>`, and records a best-effort `backup.restore` audit entry in the restored database. The restore script verifies checksums, recreates the schema, restores DB and uploads, checks manifest row counts, and verifies the Alembic revision.

The UI/API restore requires the current database revision to match the backup's `db_revision`; restore older revisions with the CLI and then run migrations during an upgrade.

### Restore (CLI)

Restore into a clean/empty DB. The script refuses a non-empty target DB unless `--force --confirm-restore <backup-dir>` is provided.

```bash
export DATABASE_URL='postgresql://...'
./deploy/restore.sh ./backups/<UTC-ts> --database-url "$DATABASE_URL" --uploads-dir ./uploads
```

Forced restore (destructive; take a fresh backup first):

```bash
./deploy/restore.sh ./backups/<UTC-ts> --database-url "$DATABASE_URL" --uploads-dir ./uploads \
  --force --confirm-restore ./backups/<UTC-ts>
```

### Container deployment notes

The API/worker image includes `postgresql-client` and `zstd`. Compose mounts `deploy/` read-only at `/app/deploy`, shares `/app/data` (imports/uploads) between API and worker via `app_data`, and shares `/app/backups` via the `backups` volume. Set `BACKUP_DIR` and `UPLOADS_DIR` if you need different paths.

Restore on an installed stack (destructive; ask for a maintenance window):

```bash
$COMPOSE up -d postgres
$COMPOSE run --rm --no-deps -T --entrypoint bash api /app/deploy/restore.sh \
  /app/backups/<UTC-ts> --force --confirm-restore /app/backups/<UTC-ts>
$COMPOSE up -d api worker web
```

For the full backup/restore/rotation/retention runbook and the quarterly
restore drill into a scratch stack, see [runbook.md](runbook.md). The upgrade
script also prints stack-specific rollback commands using this same restore
path.

## Update checks

Admin can trigger a version-only update check (GitHub releases metadata, 5s timeout, no download/exec). Disable with `UPDATE_CHECK_ENABLED=false` or the Admin settings toggle (`update_check.enabled=false`).
