#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Create a LibreSchedule backup (DB custom dump + uploads archive + manifest + checksums).
# Safe for host cron and for the in-app backup job (B11).
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: backup.sh [--output-dir DIR] [--uploads-dir DIR] [--database-url URL] [--retention-days N]

Creates backups/<UTC-ts>/ containing:
  db.dump            pg_dump custom format (-Fc)
  uploads.tar.zst    uploads archive (empty archive if uploads dir missing/empty)
  manifest.json      metadata (version, db revision, created_at, counts, files)
  SHA256SUMS         sha256 checksums for the backup files

Environment (flags override):
  DATABASE_URL            (required) postgres connection URL
  BACKUP_DIR              default: ./backups
  UPLOADS_DIR             default: ./uploads
  BACKUP_RETENTION_DAYS   default: 30 (prune older backup dirs)
  LIBRESCHEDULE_APP_VERSION / APP_VERSION  recorded in manifest
USAGE
}

OUTPUT_DIR="${BACKUP_DIR:-./backups}"
UPLOADS_DIR="${UPLOADS_DIR:-./uploads}"
DB_URL="${DATABASE_URL:-}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
APP_VERSION="${LIBRESCHEDULE_APP_VERSION:-${APP_VERSION:-}}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    --uploads-dir) UPLOADS_DIR="$2"; shift 2 ;;
    --database-url) DB_URL="$2"; shift 2 ;;
    --retention-days) RETENTION_DAYS="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$DB_URL" ]]; then
  echo "ERROR: DATABASE_URL is required" >&2
  exit 2
fi

# Normalize SQLAlchemy URL -> libpq URL for pg_dump/psql.
PG_URL="$DB_URL"
PG_URL="${PG_URL/postgresql+psycopg://postgresql://}"
PG_URL="${PG_URL/postgres+psycopg://postgresql://}"

sha256_cmd() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$@"
  else
    shasum -a 256 "$@"
  fi
}
if ! [[ "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "ERROR: BACKUP_RETENTION_DAYS must be an integer" >&2
  exit 2
fi

umask 077
TS="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$OUTPUT_DIR/$TS"
TMP="$DEST.tmp.$$"
mkdir -p "$OUTPUT_DIR"
rm -rf "$TMP"
mkdir -p "$TMP"

cleanup() {
  rm -rf "$TMP"
}
trap cleanup ERR

echo "backup: creating $DEST"

# --- DB dump (custom format) ---
pg_dump --format=custom --no-owner --no-privileges --file="$TMP/db.dump" "$PG_URL"

# --- uploads archive ---
if [[ -d "$UPLOADS_DIR" ]]; then
  # Deterministic-ish archive; include contents of uploads dir.
  tar --use-compress-program="zstd -q -T0" -cf "$TMP/uploads.tar.zst" -C "$UPLOADS_DIR" .
else
  mkdir -p "$TMP/_empty_uploads"
  tar --use-compress-program="zstd -q -T0" -cf "$TMP/uploads.tar.zst" -C "$TMP" _empty_uploads
  rm -rf "$TMP/_empty_uploads"
fi

# --- manifest (row counts + revision) ---
DB_REVISION="$(psql "$PG_URL" -Atc "SELECT version_num FROM alembic_version LIMIT 1" 2>/dev/null || true)"
APP_VERSION="${APP_VERSION:-unknown}"
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Row-count summary (best-effort; only real tables).
ROW_COUNTS_JSON="$(psql "$PG_URL" -Atc "
SELECT COALESCE(json_object_agg(tablename, rowcount), '{}'::json)
FROM (
  SELECT relname AS tablename, n_live_tup::bigint AS rowcount
  FROM pg_stat_user_tables
  ORDER BY relname
) t;
" 2>/dev/null || echo '{}')"

DB_DUMP_SIZE="$(wc -c < "$TMP/db.dump" | tr -d ' ')"
UPLOADS_SIZE="$(wc -c < "$TMP/uploads.tar.zst" | tr -d ' ')"
DB_DUMP_SHA256="$(sha256_cmd "$TMP/db.dump" | awk '{print $1}')"
UPLOADS_SHA256="$(sha256_cmd "$TMP/uploads.tar.zst" | awk '{print $1}')"

# Write manifest via python for safe JSON (available in container/host with python3).
python3 - <<'PY' "$TMP/manifest.json" "$APP_VERSION" "$DB_REVISION" "$CREATED_AT" "$ROW_COUNTS_JSON" "$DB_DUMP_SIZE" "$UPLOADS_SIZE" "$DB_DUMP_SHA256" "$UPLOADS_SHA256" "$TS"
import json, sys
path, app_version, db_revision, created_at, row_counts_raw, db_size, up_size, db_sha, up_sha, ts = sys.argv[1:11]
try:
    row_counts = json.loads(row_counts_raw) if row_counts_raw else {}
except Exception:
    row_counts = {}
manifest = {
    "backup_id": ts,
    "created_at": created_at,
    "app_version": app_version,
    "db_revision": db_revision or None,
    "row_counts": row_counts,
    "files": [
        {"name": "db.dump", "sha256": db_sha, "size_bytes": int(db_size)},
        {"name": "uploads.tar.zst", "sha256": up_sha, "size_bytes": int(up_size)},
    ],
}
with open(path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2, sort_keys=True)
    f.write("\n")
PY

# --- checksums (include manifest itself) ---
(
  cd "$TMP"
  if command -v sha256sum >/dev/null 2>&1; then sha256sum db.dump uploads.tar.zst manifest.json > SHA256SUMS; else shasum -a 256 db.dump uploads.tar.zst manifest.json > SHA256SUMS; fi
)

# Atomic move into place
mv "$TMP" "$DEST"
trap - ERR

echo "backup: wrote $DEST"

# --- retention pruning (only backup-shaped dirs: YYYYMMDDTHHMMSSZ) ---
if [[ "$RETENTION_DAYS" -gt 0 ]]; then
  # prune dirs older than N days based on mtime; only match timestamp pattern
  find "$OUTPUT_DIR" -mindepth 1 -maxdepth 1 -type d -name '????????T??????Z' -mtime "+$RETENTION_DAYS" -print -exec rm -rf {} \; | sed 's/^/backup: pruned /' || true
fi

echo "backup: ok"
