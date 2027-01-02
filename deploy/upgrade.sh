#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# LibreSchedule upgrade script (B27).
# Order: preflight -> mandatory backup (unless --skip-backup) -> optional git
# pull (--pull only) -> pull/build or offline bundle load -> compose up
# (migrate runs via compose) -> wait /healthz + /readyz -> rollback instructions.
# Works offline / without git when --offline <bundle> is used.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/upgrade.sh [options]

Safe single-host upgrade. Creates a pre-upgrade backup first (refuses if the
backup fails unless --skip-backup is explicit), then updates images/builds and
starts the compose stack (the one-shot `migrate` service applies Alembic
migrations), and waits for /healthz and /readyz. Never prints env contents.

Options:
  --env-file <path>            Compose env file (default: <app-dir>/.env)
  --project <name>             Docker Compose project name (default: libreschedule)
  --compose-file <path>        Compose file (default: <app-dir>/deploy/docker-compose.yml)
  --app-dir <path>             Repo/app directory (default: repo root of this script)
  --tag <tag>                  Upgrade to image tag: API_IMAGE/WEB_IMAGE tag is
                               replaced with <tag>; pulls those images, then
                               `up -d --no-build` (mutually exclusive with --offline)
  --pull                       git fetch + pull --ff-only first (clean tree only);
                               omitted by default so offline/no-git hosts work
  --offline <bundle.tar.gz>    Load prebuilt images from an offline bundle
                               (deploy/load-offline.sh) and `up -d --no-build`
  --skip-backup                Explicitly skip the mandatory pre-upgrade backup
  --backup-retention-days <N>  Passed to backup.sh (default: BACKUP_RETENTION_DAYS or 30)
  --tls off|internal           TLS mode (default: TLS_MODE from env file, else off);
                               internal adds deploy/docker-compose.tls.yml
  --health-timeout <sec>       Seconds to wait for health endpoints (default: 180)
  --dry-run                    Preflight + print planned actions; change nothing
  -h, --help                   Show this help

Examples:
  deploy/upgrade.sh --env-file /opt/libreschedule/.env
  deploy/upgrade.sh --env-file .env --tag v1.2.3
  deploy/upgrade.sh --env-file .env --offline libreschedule-offline-v1.2.3.tar.gz
  deploy/upgrade.sh --env-file .env --skip-backup --dry-run
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CALLER_PWD="$(pwd)"

PROJECT="${PROJECT:-libreschedule}"
APP_DIR="${APP_DIR:-$ROOT_DIR}"
ENV_FILE=""
ENV_FILE_SET=0
COMPOSE_FILE=""
TAG=""
DO_PULL=0
OFFLINE=""
SKIP_BACKUP=0
RETENTION_DAYS=""
TLS_MODE_ARG=""
TLS_MODE=""
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"
DRY_RUN=0

log() { printf '[upgrade] %s\n' "$*"; }
warn() { printf '[upgrade] WARNING: %s\n' "$*" >&2; }
die() { printf '[upgrade] ERROR: %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file) ENV_FILE="${2:?--env-file requires a path}"; ENV_FILE_SET=1; shift 2 ;;
    --project) PROJECT="${2:?--project requires a name}"; shift 2 ;;
    --compose-file) COMPOSE_FILE="${2:?--compose-file requires a path}"; shift 2 ;;
    --app-dir) APP_DIR="${2:?--app-dir requires a path}"; shift 2 ;;
    --tag) TAG="${2:?--tag requires a value}"; shift 2 ;;
    --pull) DO_PULL=1; shift ;;
    --offline) OFFLINE="${2:?--offline requires a bundle path}"; shift 2 ;;
    --skip-backup) SKIP_BACKUP=1; shift ;;
    --backup-retention-days) RETENTION_DAYS="${2:?--backup-retention-days requires a number}"; shift 2 ;;
    --tls) TLS_MODE_ARG="${2:?--tls requires off|internal}"; shift 2 ;;
    --health-timeout) HEALTH_TIMEOUT="${2:?--health-timeout requires seconds}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ "$APP_DIR" != /* ]]; then APP_DIR="$CALLER_PWD/$APP_DIR"; fi
if [[ "$ENV_FILE_SET" -eq 0 ]]; then
  ENV_FILE="$APP_DIR/.env"
elif [[ "$ENV_FILE" != /* ]]; then
  ENV_FILE="$CALLER_PWD/$ENV_FILE"
fi
if [[ -z "$COMPOSE_FILE" ]]; then
  COMPOSE_FILE="deploy/docker-compose.yml"
fi
if [[ "$COMPOSE_FILE" != /* ]]; then
  COMPOSE_FILE="$APP_DIR/$COMPOSE_FILE"
fi
if [[ -n "$OFFLINE" && "$OFFLINE" != /* ]]; then
  OFFLINE="$CALLER_PWD/$OFFLINE"
fi

[[ -d "$APP_DIR" ]] || die "app dir not found: $APP_DIR"
[[ -f "$ENV_FILE" ]] || die "env file not found: $ENV_FILE (pass --env-file)"
[[ -f "$COMPOSE_FILE" ]] || die "compose file not found: $COMPOSE_FILE"
if [[ -n "$OFFLINE" ]] && [[ ! -f "$OFFLINE" ]]; then
  die "offline bundle not found: $OFFLINE"
fi
if [[ -n "$OFFLINE" && -n "$TAG" ]]; then
  die "use either --offline <bundle> or --tag <tag>, not both"
fi
if [[ -n "$OFFLINE" ]] && [[ "$DO_PULL" -eq 1 ]]; then
  die "--offline cannot be combined with --pull (offline hosts have no git fetch)"
fi
case "$HEALTH_TIMEOUT" in
  ''|*[!0-9]*) die "--health-timeout must be an integer number of seconds" ;;
esac

read_env_value() {
  local key="$1" file="$2" line
  [[ -f "$file" ]] || return 0
  line="$(grep -E "^[[:space:]]*${key}=" "$file" | tail -n 1 || true)"
  [[ -n "$line" ]] || return 0
  line="${line#*=}"
  line="${line%$'\r'}"
  line="${line%\"}"; line="${line#\"}"
  line="${line%\'}"; line="${line#\'}"
  printf '%s' "$line"
}

WEB_PORT="$(read_env_value WEB_PORT "$ENV_FILE")"
WEB_PORT="${WEB_PORT:-8080}"
TLS_PORT="$(read_env_value TLS_PORT "$ENV_FILE")"
TLS_PORT="${TLS_PORT:-443}"
ENV_TLS_MODE="$(read_env_value TLS_MODE "$ENV_FILE")"
ENV_TLS_MODE="${ENV_TLS_MODE:-off}"
API_IMAGE="$(read_env_value API_IMAGE "$ENV_FILE")"
API_IMAGE="${API_IMAGE:-libreschedule-api:local}"
WEB_IMAGE="$(read_env_value WEB_IMAGE "$ENV_FILE")"
WEB_IMAGE="${WEB_IMAGE:-libreschedule-web:local}"
if [[ -z "$RETENTION_DAYS" ]]; then
  RETENTION_DAYS="$(read_env_value BACKUP_RETENTION_DAYS "$ENV_FILE")"
fi
RETENTION_DAYS="${RETENTION_DAYS:-30}"
if [[ -z "$TLS_MODE_ARG" ]]; then
  TLS_MODE="$ENV_TLS_MODE"
else
  TLS_MODE="$TLS_MODE_ARG"
fi
case "$TLS_MODE" in off|internal) ;; *) die "TLS mode must be off or internal (got: $TLS_MODE)" ;; esac
case "$TLS_PORT" in ''|*[!0-9]*) die "TLS_PORT must be numeric" ;; esac
case "$WEB_PORT" in ''|*[!0-9]*) die "WEB_PORT must be numeric" ;; esac
case "$RETENTION_DAYS" in ''|*[!0-9]*) die "backup retention days must be numeric" ;; esac
[[ "$RETENTION_DAYS" -ge 0 ]] || die "backup retention days must be >= 0"

TLS_COMPOSE_FILE="$(dirname "$COMPOSE_FILE")/docker-compose.tls.yml"
if [[ "$TLS_MODE" == "internal" && ! -f "$TLS_COMPOSE_FILE" ]]; then
  die "TLS compose override not found: $TLS_COMPOSE_FILE"
fi

COMPOSE_ARGS=(-p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE")
if [[ "$TLS_MODE" == "internal" ]]; then
  COMPOSE_ARGS+=(-f "$TLS_COMPOSE_FILE")
fi
compose() {
  docker compose "${COMPOSE_ARGS[@]}" "$@"
}

# ---- preflight ----
MISSING_PREREQ=""
if ! command -v docker >/dev/null 2>&1; then
  MISSING_PREREQ="${MISSING_PREREQ}  - docker
"
elif ! docker compose version >/dev/null 2>&1; then
  MISSING_PREREQ="${MISSING_PREREQ}  - docker compose (Compose v2 plugin)
"
fi
if ! command -v curl >/dev/null 2>&1; then
  MISSING_PREREQ="${MISSING_PREREQ}  - curl
"
fi
if [[ -n "$MISSING_PREREQ" ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    warn "missing prerequisites (ignored in dry-run):"
    printf '%s' "$MISSING_PREREQ" >&2
  else
    printf '[upgrade] ERROR: missing prerequisites:\n' >&2
    printf '%s' "$MISSING_PREREQ" >&2
    exit 1
  fi
fi

PREV_SHA=""
if command -v git >/dev/null 2>&1 && git -C "$APP_DIR" rev-parse HEAD >/dev/null 2>&1; then
  PREV_SHA="$(git -C "$APP_DIR" rev-parse --short HEAD 2>/dev/null || true)"
fi

if [[ "$DO_PULL" -eq 1 ]]; then
  if command -v git >/dev/null 2>&1 && git -C "$APP_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    if [[ -n "$(git -C "$APP_DIR" status --porcelain --untracked-files=normal 2>/dev/null || true)" ]]; then
      die "--pull requires a clean git working tree (commit, stash, or clean first)"
    fi
  elif [[ "$DRY_RUN" -eq 1 ]]; then
    warn "--pull: $APP_DIR is not a git checkout (ignored in dry-run)"
  else
    die "--pull requires a git checkout with git installed"
  fi
fi

if [[ -n "$OFFLINE" && "$DRY_RUN" -eq 1 ]]; then
  bash "$ROOT_DIR/deploy/load-offline.sh" --verify-only "$OFFLINE"
fi

log "project: $PROJECT"
log "app dir: $APP_DIR"
log "compose file: $COMPOSE_FILE"
if [[ "$TLS_MODE" == "internal" ]]; then log "tls: internal ($TLS_COMPOSE_FILE)"; else log "tls: off"; fi
log "env file: $ENV_FILE (contents not shown)"
if [[ -n "$PREV_SHA" ]]; then log "current git sha: $PREV_SHA"; fi

# ---- backup (mandatory unless --skip-backup) ----
BACKUP_DONE=0
BACKUP_PATH=""
if [[ "$SKIP_BACKUP" -eq 1 ]]; then
  warn "pre-upgrade backup SKIPPED by explicit --skip-backup"
else
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run]'
    printf ' %q' docker compose "${COMPOSE_ARGS[@]}" exec -T api bash /app/deploy/backup.sh --retention-days "$RETENTION_DAYS"
    printf '\n'
    printf '[dry-run]   (fallback if api is not running: docker compose ... run --rm --no-deps -T --entrypoint bash api /app/deploy/backup.sh --retention-days %q)\n' "$RETENTION_DAYS"
  else
    log "creating mandatory pre-upgrade backup (backup.sh in api container)"
    first_output=""
    if backup_output="$(compose exec -T api bash /app/deploy/backup.sh --retention-days "$RETENTION_DAYS" 2>&1)"; then
      printf '%s\n' "$backup_output"
    else
      first_output="$backup_output"
      log "api container not running or exec failed; trying one-off api container for backup"
      if backup_output="$(compose run --rm --no-deps -T --entrypoint bash api /app/deploy/backup.sh --retention-days "$RETENTION_DAYS" 2>&1)"; then
        printf '%s\n' "$backup_output"
      else
        printf '%s\n' "$first_output" >&2 || true
        printf '%s\n' "$backup_output" >&2 || true
        die "pre-upgrade backup failed; refusing to upgrade (fix backup or pass --skip-backup explicitly)"
      fi
    fi
    BACKUP_DONE=1
    BACKUP_PATH="$(printf '%s\n' "$backup_output" | sed -n 's/^backup: wrote //p' | tail -n 1)"
    if [[ -n "$BACKUP_PATH" ]]; then
      log "backup completed: $BACKUP_PATH"
    else
      warn "backup command succeeded; backup path was not parsed from its output"
    fi
  fi
fi

# ---- optional git pull (never run unless --pull) ----
if [[ "$DO_PULL" -eq 1 ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] git -C %q fetch --prune\n' "$APP_DIR"
    printf '[dry-run] git -C %q pull --ff-only\n' "$APP_DIR"
  else
    log "git fetch/pull --ff-only (--pull)"
    git -C "$APP_DIR" fetch --prune
    if ! pull_output="$(git -C "$APP_DIR" pull --ff-only 2>&1)"; then
      printf '%s\n' "$pull_output" >&2
      die "git pull --ff-only failed; stack was not changed"
    fi
    printf '%s\n' "$pull_output"
  fi
fi

# ---- image tag override ----
API_IMAGE_OVERRIDE=""
WEB_IMAGE_OVERRIDE=""
retag_image() {
  local img="$1" tag="$2" last
  if [[ "$img" == *@* ]]; then
    printf '%s:%s' "${img%%@*}" "$tag"
    return
  fi
  last="${img##*:}"
  if [[ "$last" == */* || "$last" == "$img" ]]; then
    printf '%s:%s' "$img" "$tag"
  else
    printf '%s:%s' "${img%:*}" "$tag"
  fi
}
if [[ -n "$TAG" ]]; then
  API_IMAGE_OVERRIDE="$(retag_image "$API_IMAGE" "$TAG")"
  WEB_IMAGE_OVERRIDE="$(retag_image "$WEB_IMAGE" "$TAG")"
  log "image tag override: API_IMAGE=$API_IMAGE_OVERRIDE WEB_IMAGE=$WEB_IMAGE_OVERRIDE"
fi

dry_compose() {
  printf '[dry-run]'
  if [[ -n "$API_IMAGE_OVERRIDE" ]]; then
    printf ' API_IMAGE=%q WEB_IMAGE=%q' "$API_IMAGE_OVERRIDE" "$WEB_IMAGE_OVERRIDE"
  fi
  printf ' docker compose'
  printf ' %q' "${COMPOSE_ARGS[@]}" "$@"
  printf '\n'
}

verify_compose_images() {
  if ! compose_images="$(compose config --images 2>/dev/null)"; then
    die "could not enumerate compose images"
  fi
  for img in $compose_images; do
    if ! docker image inspect "$img" >/dev/null 2>&1; then
      die "offline bundle did not provide required image: $img (check API_IMAGE/WEB_IMAGE in $ENV_FILE)"
    fi
  done
}

if [[ "$TLS_MODE" == "internal" ]]; then
  HEALTH_BASE="https://127.0.0.1:${TLS_PORT}"
  CURL_TLS_OPT="-k"
else
  HEALTH_BASE="http://127.0.0.1:${WEB_PORT}"
  CURL_TLS_OPT=""
fi

print_rollback() {
  local backup_ref compose_hint tls_flag=""
  if [[ "$TLS_MODE" == "internal" ]]; then
    tls_flag=" -f $TLS_COMPOSE_FILE"
  fi
  compose_hint="docker compose -p $PROJECT --env-file $ENV_FILE -f $COMPOSE_FILE${tls_flag}"
  if [[ "$BACKUP_DONE" -eq 1 ]]; then
    backup_ref="${BACKUP_PATH:-<pre-upgrade backup directory printed above>}"
  else
    backup_ref="${BACKUP_PATH:-<latest pre-upgrade backup in the backups volume>}"
  fi
  cat <<EOF
[upgrade] Rollback instructions:
  1. Restore the pre-upgrade backup (destructive; replaces DB + uploads):
       ${compose_hint} up -d postgres
       ${compose_hint} run --rm --no-deps -T --entrypoint bash api /app/deploy/restore.sh "${backup_ref}" --force --confirm-restore "${backup_ref}"
     - Backup ref: ${backup_ref}
     - If --skip-backup was used, pick the latest verified backup from the backups volume.
     - The backup also exists inside the compose 'backups' volume; copy it to the host
       if you prefer: docker compose ... cp api:/app/backups/<ts> ./backups/<ts>
  2. Roll back code/images:
     - Previous git sha: ${PREV_SHA:-unknown}; checkout the previous commit/tag if --pull was used.
     - Restore previous API_IMAGE/WEB_IMAGE pins in ${ENV_FILE} (or your .env backup).
     - Start the previous stack: ${compose_hint} up -d --no-build (or --build for local code).
  3. Verify ${HEALTH_BASE}/healthz and ${HEALTH_BASE}/readyz.
     Migrations are forward-only: restoring the pre-upgrade DB is the supported rollback.
EOF
}

# ---- apply images/builds and start stack ----
if [[ -n "$OFFLINE" ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] bash %q %q\n' "$ROOT_DIR/deploy/load-offline.sh" "$OFFLINE"
    dry_compose up -d --no-build
  else
    log "loading offline bundle"
    bash "$ROOT_DIR/deploy/load-offline.sh" "$OFFLINE"
    verify_compose_images
    log "starting stack from loaded images (no build/pull)"
    if ! compose up -d --no-build; then
      print_rollback
      die "docker compose up failed"
    fi
  fi
elif [[ -n "$TAG" ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    dry_compose pull api web
    dry_compose up -d --no-build
  else
    export API_IMAGE="$API_IMAGE_OVERRIDE"
    export WEB_IMAGE="$WEB_IMAGE_OVERRIDE"
    log "pulling api/web images for tag $TAG"
    if ! compose pull api web; then
      print_rollback
      die "docker compose pull failed for tag $TAG"
    fi
    log "starting stack with tag $TAG (migrate runs via compose)"
    if ! compose up -d --no-build; then
      print_rollback
      die "docker compose up failed"
    fi
  fi
else
  if [[ "$DRY_RUN" -eq 1 ]]; then
    dry_compose pull
    printf '[dry-run]   (pull is best-effort for local-only builds)\n'
    dry_compose up -d --build
  else
    log "pulling images (best effort; local builds are rebuilt next)"
    compose pull || true
    log "building and starting stack (migrate runs via compose)"
    if ! compose up -d --build; then
      print_rollback
      die "docker compose up --build failed"
    fi
  fi
fi

# ---- post-check: healthz + readyz ----
wait_for_url() {
  local name="$1" url="$2" timeout="$3"
  local deadline now
  deadline=$(( $(date +%s) + timeout ))
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] wait for %s (%s) timeout=%ss\n' "$name" "$url" "$timeout"
    return 0
  fi
  log "waiting for $name ($url, timeout ${timeout}s)"
  while true; do
    if [[ -n "$CURL_TLS_OPT" ]]; then
      if curl -kfsS --max-time 5 "$url" >/dev/null 2>&1; then
        log "$name: ok"
        return 0
      fi
    else
      if curl -fsS --max-time 5 "$url" >/dev/null 2>&1; then
        log "$name: ok"
        return 0
      fi
    fi
    now="$(date +%s)"
    if [[ "$now" -ge "$deadline" ]]; then
      return 1
    fi
    sleep 2
  done
}

NEW_SHA=""
if [[ "$DRY_RUN" -eq 0 ]]; then
  if command -v git >/dev/null 2>&1 && git -C "$APP_DIR" rev-parse HEAD >/dev/null 2>&1; then
    NEW_SHA="$(git -C "$APP_DIR" rev-parse --short HEAD 2>/dev/null || true)"
  fi
fi

if ! wait_for_url "healthz" "${HEALTH_BASE}/healthz" "$HEALTH_TIMEOUT" \
  || ! wait_for_url "readyz" "${HEALTH_BASE}/readyz" "$HEALTH_TIMEOUT"; then
  if [[ "$DRY_RUN" -eq 0 ]]; then
    log "service status:"
    compose ps || true
  fi
  print_rollback
  die "stack did not become healthy within ${HEALTH_TIMEOUT}s; inspect logs with: docker compose -p $PROJECT --env-file $ENV_FILE -f $COMPOSE_FILE logs --tail=100"
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  log "dry-run complete; no backup taken, no files/images changed"
  exit 0
fi

if [[ -n "$NEW_SHA" ]]; then
  log "upgrade complete (git sha $NEW_SHA)"
else
  log "upgrade complete"
fi
print_rollback
