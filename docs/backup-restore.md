# Backup and Restore

LibreSchedule backups are local-disk artifacts managed by `deploy/backup.sh` and `deploy/restore.sh` (CLI-only). There is no in-UI restore.

## What a backup contains

`deploy/backup.sh` creates `backups/<UTC-ts>/`:

- `db.dump` — PostgreSQL custom-format dump (`pg_dump -Fc`)
- `uploads.tar.zst` — archive of the uploads directory
- `manifest.json` — app version, DB Alembic revision, UTC timestamp, row-count summary, file list
- `SHA256SUMS` — SHA-256 checksums for backup files

The script exits non-zero on any step failure and prunes backup directories older than `BACKUP_RETENTION_DAYS` (default 30).

## Create a backup (CLI)

```bash
export DATABASE_URL='postgresql://...'
./deploy/backup.sh --output-dir ./backups --uploads-dir ./uploads --retention-days 30
```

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

## Restore (CLI only)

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

On success the script restores DB + uploads, verifies manifest row counts and Alembic revision, and prints the revision.

## Update checks

Admin can trigger a version-only update check (GitHub releases metadata, 5s timeout, no download/exec). Disable with `UPDATE_CHECK_ENABLED=false` or the Admin settings toggle (`update_check.enabled=false`).
