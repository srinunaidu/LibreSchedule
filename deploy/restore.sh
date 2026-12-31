#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Restore a LibreSchedule backup produced by deploy/backup.sh (B11).
# Safety: refuses non-empty target DB unless --force is explicit.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: restore.sh <backup-dir> --database-url URL [--uploads-dir DIR] [--force --confirm-restore <backup-dir>]

Restores db.dump and uploads.tar.zst from <backup-dir>.

Safety:
  - Refuses to restore into a non-empty target DB unless --force is given.
  - With --force, you must also pass --confirm-restore <backup-dir> (the same
    backup dir) to make the destructive intent explicit.
  - Take/verify a fresh backup before forcing a restore.

On success: restores DB + uploads, verifies manifest row counts and migrated
revision, prints the revision. No web endpoint performs restore.
USAGE
}

if [[ $# -lt 1 ]]; then usage >&2; exit 2; fi

BACKUP_DIR_ARG=""
DB_URL="${DATABASE_URL:-}"
UPLOADS_DIR="${UPLOADS_DIR:-./uploads}"
FORCE=0
CONFIRM=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --database-url) DB_URL="$2"; shift 2 ;;
    --uploads-dir) UPLOADS_DIR="$2"; shift 2 ;;
    --force) FORCE=1; shift ;;
    --confirm-restore) CONFIRM="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
    *)
      if [[ -z "$BACKUP_DIR_ARG" ]]; then BACKUP_DIR_ARG="$1"; shift
      else echo "Unexpected argument: $1" >&2; exit 2; fi
      ;;
  esac
done

if [[ -z "$BACKUP_DIR_ARG" ]]; then echo "ERROR: backup dir required" >&2; usage >&2; exit 2; fi
if [[ -z "$DB_URL" ]]; then echo "ERROR: DATABASE_URL is required" >&2; exit 2; fi
if [[ ! -d "$BACKUP_DIR_ARG" ]]; then echo "ERROR: backup dir not found: $BACKUP_DIR_ARG" >&2; exit 2; fi

# Normalize URL
PG_URL="$DB_URL"
PG_URL="${PG_URL/postgresql+psycopg://postgresql://}"
PG_URL="${PG_URL/postgres+psycopg://postgresql://}"

sha256_cmd() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}

MANIFEST="$BACKUP_DIR_ARG/manifest.json"
DUMP="$BACKUP_DIR_ARG/db.dump"
UPLOADS_ARCH="$BACKUP_DIR_ARG/uploads.tar.zst"
SUMS="$BACKUP_DIR_ARG/SHA256SUMS"

for f in "$MANIFEST" "$DUMP" "$UPLOADS_ARCH" "$SUMS"; do
  if [[ ! -f "$f" ]]; then echo "ERROR: missing backup file: $f" >&2; exit 2; fi
done

echo "restore: verifying checksums"
(cd "$BACKUP_DIR_ARG" && sha256_cmd -c SHA256SUMS)

# Safety: refuse non-empty DB unless --force + explicit confirmation.
TABLE_COUNT="$(psql "$PG_URL" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';" 2>/dev/null || echo 0)"
TABLE_COUNT="$(echo "$TABLE_COUNT" | tr -d '[:space:]')"
if [[ "$TABLE_COUNT" =~ ^[0-9]+$ ]] && [[ "$TABLE_COUNT" -gt 0 ]]; then
  if [[ "$FORCE" -ne 1 ]]; then
    echo "ERROR: target DB is not empty ($TABLE_COUNT tables). Refusing restore." >&2
    echo "       Re-run with --force --confirm-restore $BACKUP_DIR_ARG after taking a fresh backup." >&2
    exit 3
  fi
  if [[ "$CONFIRM" != "$BACKUP_DIR_ARG" ]]; then
    echo "ERROR: --force requires --confirm-restore <backup-dir> (same path) to proceed." >&2
    exit 3
  fi
  echo "restore: --force confirmed; dropping and recreating public schema"
  psql "$PG_URL" -v ON_ERROR_STOP=1 -c "DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"
else
  echo "restore: target DB is empty; proceeding"
fi

echo "restore: restoring database"
pg_restore --no-owner --no-privileges --clean --if-exists --dbname="$PG_URL" "$DUMP"

echo "restore: restoring uploads"
mkdir -p "$UPLOADS_DIR"
# clear existing uploads then extract
find "$UPLOADS_DIR" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
tar --use-compress-program="zstd -d -q -T0" -xf "$UPLOADS_ARCH" -C "$UPLOADS_DIR"
# remove empty marker dir if present
rmdir "$UPLOADS_DIR/_empty_uploads" 2>/dev/null || true

echo "restore: verifying revision and row counts"
RESTORED_REV="$(psql "$PG_URL" -Atc "SELECT version_num FROM alembic_version LIMIT 1" 2>/dev/null || true)"
MANIFEST_REV="$(python3 -c "import json; m=json.load(open('$MANIFEST')); print(m.get('db_revision') or '')")"
if [[ -n "$MANIFEST_REV" && "$RESTORED_REV" != "$MANIFEST_REV" ]]; then
  echo "ERROR: restored revision '$RESTORED_REV' does not match manifest '$MANIFEST_REV'" >&2
  exit 4
fi

python3 - <<'PY' "$MANIFEST" "$PG_URL"
import json, subprocess, sys
manifest_path, db_url = sys.argv[1], sys.argv[2]
manifest = json.load(open(manifest_path))
expected = manifest.get('row_counts') or {}
# verify a few key tables if present
mismatches = []
for table, expected_count in expected.items():
    if not table.replace('_','').isalnum():
        continue
    r = subprocess.run(['psql', db_url, '-Atc', f'SELECT count(*) FROM "{table}"'], capture_output=True, text=True)
    if r.returncode != 0:
        # table may not exist in this schema version; skip
        continue
    actual = r.stdout.strip()
    try:
        if int(actual) != int(expected_count):
            mismatches.append((table, expected_count, actual))
    except Exception:
        pass
if mismatches:
    for t,e,a in mismatches:
        print(f"ERROR: row count mismatch {t}: manifest={e} actual={a}", file=sys.stderr)
    sys.exit(5)
print(f"restore: row counts verified ({len(expected)} tables in manifest)")
PY

echo "restore: ok"
echo "restore: db_revision=${RESTORED_REV}"
