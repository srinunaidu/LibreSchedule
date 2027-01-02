#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# LibreSchedule single-VM installer (B26).
# Creates a 0600 .env with generated secrets (never printed), builds or loads
# prebuilt images, starts the compose stack, and waits for /healthz + /readyz.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/install.sh [options]

Clean single-VM install on Linux with Docker Engine + Compose plugin.
Online mode builds images with Docker Compose; offline mode loads a prebuilt
bundle created by deploy/offline-bundle.sh and starts with --no-build.

Options:
  --domain <host>          Public/LAN hostname for BASE_URL/PUBLIC_BASE_URL
                           (scheme defaults to http, or https with --tls internal)
  --base-url <url>         Full base URL, e.g. http://192.168.1.10:8080
                           (mutually exclusive with --domain)
  --port <port>            Host HTTP port (default: 8080, env WEB_PORT)
  --tls off|internal       off (default, HTTP/LAN-first) or internal (Caddy
                           `tls internal` self-signed LAN TLS via
                           deploy/docker-compose.tls.yml; serves 443, HTTP
                           redirect on --port)
  --profile small|standard|large
                           Sizing profile (default: small, <= ~1k associates;
                           standard ~1k-3k; large up to 10k associates)
  --offline <bundle.tar.gz> Install from an offline image bundle (no pull/build)
  --skip-prerender         Skip Chromium prerender during web image build
                           (emergency fast build; logs in as SKIP_PRERENDER=1)
  --with-backup-cron       Install a host cron line that runs deploy/backup.sh
                           daily at 02:00 inside the api container
  --force                  Back up an existing .env (0600) and regenerate it
  --env-file <path>        Env file to create (default: <repo>/.env)
  --project <name>         Docker Compose project name (default: libreschedule)
  --health-timeout <sec>   Seconds to wait for health endpoints (default: 180)
  --dry-run                Validate inputs/print actions; write nothing, run nothing
  -h, --help               Show this help

Secrets (POSTGRES_PASSWORD, SESSION_SECRET, ENCRYPTION_KEY) are generated
randomly and written only to the 0600 env file; they are never printed.
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CALLER_PWD="$(pwd)"

PROJECT="${PROJECT:-libreschedule}"
ENV_FILE="$ROOT_DIR/.env"
ENV_FILE_CUSTOM=0
COMPOSE_FILE="$ROOT_DIR/deploy/docker-compose.yml"
TLS_COMPOSE_FILE="$ROOT_DIR/deploy/docker-compose.tls.yml"
DOMAIN=""
BASE_URL=""
PORT="${WEB_PORT:-8080}"
TLS_MODE="${TLS_MODE:-off}"
TLS_PORT="${TLS_PORT:-443}"
PROFILE="small"
OFFLINE=""
SKIP_PRERENDER=0
WITH_BACKUP_CRON=0
DRY_RUN=0
FORCE=0
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-180}"

log() { printf '[install] %s\n' "$*"; }
warn() { printf '[install] WARNING: %s\n' "$*" >&2; }
die() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:?--domain requires a value}"; shift 2 ;;
    --base-url) BASE_URL="${2:?--base-url requires a value}"; shift 2 ;;
    --port) PORT="${2:?--port requires a value}"; shift 2 ;;
    --tls) TLS_MODE="${2:?--tls requires off|internal}"; shift 2 ;;
    --tls-port) TLS_PORT="${2:?--tls-port requires a value}"; shift 2 ;;
    --profile) PROFILE="${2:?--profile requires small|standard|large}"; shift 2 ;;
    --offline) OFFLINE="${2:?--offline requires a bundle path}"; shift 2 ;;
    --skip-prerender) SKIP_PRERENDER=1; shift ;;
    --with-backup-cron) WITH_BACKUP_CRON=1; shift ;;
    --force) FORCE=1; shift ;;
    --env-file) ENV_FILE="${2:?--env-file requires a path}"; ENV_FILE_CUSTOM=1; shift 2 ;;
    --project) PROJECT="${2:?--project requires a name}"; shift 2 ;;
    --health-timeout) HEALTH_TIMEOUT="${2:?--health-timeout requires seconds}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ "$ENV_FILE_CUSTOM" -eq 1 && "$ENV_FILE" != /* ]]; then
  ENV_FILE="$CALLER_PWD/$ENV_FILE"
fi
if [[ -n "$OFFLINE" && "$OFFLINE" != /* ]]; then
  OFFLINE="$CALLER_PWD/$OFFLINE"
fi

# ---- validate arguments ----
case "$PROFILE" in
  small)
    SOLVER_PARALLELISM=2
    WORKER_POLL_SECONDS=2
    PROFILE_DESC="small: up to ~1,000 associates (2-4 vCPU / 4-8 GB RAM / 80 GB SSD)"
    ;;
  standard)
    SOLVER_PARALLELISM=4
    WORKER_POLL_SECONDS=2
    PROFILE_DESC="standard: ~1,000-3,000 associates (4-8 vCPU / 16 GB RAM / 120 GB SSD)"
    ;;
  large)
    SOLVER_PARALLELISM=6
    WORKER_POLL_SECONDS=2
    PROFILE_DESC="large: up to 10,000 associates (8-16 vCPU / 32 GB RAM / 200 GB SSD)"
    ;;
  *) die "--profile must be one of: small, standard, large" ;;
esac

case "$TLS_MODE" in
  off|internal) ;;
  *) die "--tls must be off or internal" ;;
esac

case "$PORT" in
  ''|*[!0-9]*) die "--port must be a numeric port" ;;
esac
if [[ "$PORT" -lt 1 || "$PORT" -gt 65535 ]]; then die "--port must be between 1 and 65535"; fi
case "$TLS_PORT" in
  ''|*[!0-9]*) die "--tls-port must be a numeric port" ;;
esac
if [[ "$TLS_PORT" -lt 1 || "$TLS_PORT" -gt 65535 ]]; then die "--tls-port must be between 1 and 65535"; fi
case "$HEALTH_TIMEOUT" in
  ''|*[!0-9]*) die "--health-timeout must be an integer number of seconds" ;;
esac
if [[ -n "$DOMAIN" && -n "$BASE_URL" ]]; then
  die "use either --domain or --base-url, not both"
fi

SCHEME="http"
if [[ "$TLS_MODE" == "internal" ]]; then SCHEME="https"; fi

if [[ -n "$DOMAIN" ]]; then
  D="${DOMAIN%/}"
  case "$D" in
    http://*|https://*) RESOLVED_URL="$D" ;;
    *)
      if [[ "$TLS_MODE" == "internal" ]]; then
        if [[ "$TLS_PORT" == "443" ]]; then
          RESOLVED_URL="https://${D}"
        else
          RESOLVED_URL="https://${D}:${TLS_PORT}"
        fi
      elif [[ "$PORT" == "80" ]]; then
        RESOLVED_URL="http://${D}"
      else
        RESOLVED_URL="http://${D}:${PORT}"
      fi
      ;;
  esac
elif [[ -n "$BASE_URL" ]]; then
  RESOLVED_URL="${BASE_URL%/}"
else
  if [[ "$TLS_MODE" == "internal" ]]; then
    if [[ "$TLS_PORT" == "443" ]]; then
      RESOLVED_URL="https://localhost"
    else
      RESOLVED_URL="https://localhost:${TLS_PORT}"
    fi
  else
    RESOLVED_URL="http://localhost:${PORT}"
  fi
fi

case "$RESOLVED_URL" in
  http://*|https://*) ;;
  *) die "base URL must start with http:// or https:// (got: $RESOLVED_URL)" ;;
esac
if [[ "$TLS_MODE" == "internal" ]]; then
  case "$RESOLVED_URL" in
    https://*) ;;
    *) die "--tls internal requires an https:// base URL (got: $RESOLVED_URL)" ;;
  esac
fi

RESOLVED_HOST="${RESOLVED_URL#*://}"
RESOLVED_HOST="${RESOLVED_HOST%%/*}"
case "$RESOLVED_HOST" in
  \[*) RESOLVED_HOST="${RESOLVED_HOST#\[}"; RESOLVED_HOST="${RESOLVED_HOST%%]*}"; RESOLVED_HOST="[${RESOLVED_HOST}]" ;;
  *) RESOLVED_HOST="${RESOLVED_HOST%%:*}" ;;
esac
if [[ -z "$RESOLVED_HOST" ]]; then RESOLVED_HOST="localhost"; fi

if [[ -n "$OFFLINE" && ! -f "$OFFLINE" ]]; then
  die "offline bundle not found: $OFFLINE"
fi

if [[ -n "$OFFLINE" ]]; then
  if [[ ! -f "$ROOT_DIR/deploy/load-offline.sh" ]]; then
    die "deploy/load-offline.sh is missing"
  fi
fi

APP_VERSION="${APP_VERSION:-$(git -C "$ROOT_DIR" describe --tags --always 2>/dev/null || echo '0.1.0-dev')}"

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
if ! command -v openssl >/dev/null 2>&1; then
  log "note: openssl not found; random secrets will use a fallback generator"
fi
if [[ -n "$MISSING_PREREQ" ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    warn "missing prerequisites (ignored in dry-run):"
    printf '%s' "$MISSING_PREREQ" >&2
  else
    printf '[install] ERROR: missing prerequisites:\n' >&2
    printf '%s' "$MISSING_PREREQ" >&2
    exit 1
  fi
fi
if [[ "$DRY_RUN" -eq 0 ]]; then
  [[ -f "$COMPOSE_FILE" ]] || die "compose file not found: $COMPOSE_FILE"
  if [[ "$TLS_MODE" == "internal" ]]; then
    [[ -f "$TLS_COMPOSE_FILE" ]] || die "TLS compose override not found: $TLS_COMPOSE_FILE"
    [[ -f "$ROOT_DIR/deploy/Caddyfile.lan-tls" ]] || die "deploy/Caddyfile.lan-tls not found"
  fi
fi

# ---- existing env guard ----
ENV_BACKUP=""
if [[ -e "$ENV_FILE" ]]; then
  if [[ ! -f "$ENV_FILE" ]]; then die "env path exists but is not a regular file: $ENV_FILE"; fi
  if [[ "$FORCE" -ne 1 ]]; then
    die "refusing to overwrite existing env file: $ENV_FILE (use --force to back it up and regenerate; nothing was read or changed)"
  fi
  ENV_BACKUP="${ENV_FILE}.bak.$(date -u +%Y%m%dT%H%M%SZ)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    log "dry-run: would back up existing env file to $ENV_BACKUP (mode 0600)"
  else
    (umask 077; cp -p "$ENV_FILE" "$ENV_BACKUP")
    chmod 600 "$ENV_BACKUP"
    log "backed up existing env file to $ENV_BACKUP (mode 0600)"
  fi
fi

# ---- offline bundle verification/load (before writing secrets) ----
if [[ -n "$OFFLINE" ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    log "dry-run: verifying offline bundle $OFFLINE"
    bash "$ROOT_DIR/deploy/load-offline.sh" --verify-only "$OFFLINE"
  else
    bash "$ROOT_DIR/deploy/load-offline.sh" "$OFFLINE"
  fi
fi

# ---- secret generation ----
gen_secret() {
  local bytes="${1:-32}"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$bytes"
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'import secrets, sys; print(secrets.token_hex(int(sys.argv[1])))' "$bytes"
  else
    head -c "$bytes" /dev/urandom | od -An -tx1 | tr -d ' \n'
    printf '\n'
  fi
}

# ---- compose command ----
COMPOSE_ARGS=(-p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE")
if [[ "$TLS_MODE" == "internal" ]]; then
  COMPOSE_ARGS+=(-f "$TLS_COMPOSE_FILE")
fi

print_compose() {
  printf '[dry-run] docker compose'
  printf ' %q' "${COMPOSE_ARGS[@]}" "$@"
  printf '\n'
}

print_plan() {
  log "dry-run: plan (no files written, no containers started)"
  log "  project: $PROJECT"
  log "  env file: $ENV_FILE (mode 0600; secrets generated, not shown)"
  log "  base URL: $RESOLVED_URL"
  log "  public base URL: $RESOLVED_URL"
  log "  app version: $APP_VERSION"
  log "  profile: $PROFILE_DESC"
  log "  tls: $TLS_MODE"
  log "  http port: $PORT"
  if [[ "$TLS_MODE" == "internal" ]]; then log "  https port: $TLS_PORT"; fi
  if [[ -n "$OFFLINE" ]]; then
    log "  mode: offline ($OFFLINE)"
    printf '[dry-run] bash deploy/load-offline.sh %q\n' "$OFFLINE"
    print_compose up -d --no-build
  else
    log "  mode: online (compose build)"
    print_compose up -d --build
  fi
  log "  health checks: ${HEALTH_BASE_URL}/healthz and ${HEALTH_BASE_URL}/readyz (timeout ${HEALTH_TIMEOUT}s)"
  if [[ "$WITH_BACKUP_CRON" -eq 1 ]]; then
    log "  backup cron: daily 02:00 via compose exec api bash /app/deploy/backup.sh"
  fi
  log "  secrets: POSTGRES_PASSWORD, SESSION_SECRET, ENCRYPTION_KEY (generated; never printed)"
  log "  next: deploy/init-admin.sh --email <admin-email> --name <name>"
  log "dry-run complete; nothing was changed"
}

if [[ "$TLS_MODE" == "internal" ]]; then
  HEALTH_BASE_URL="https://127.0.0.1:${TLS_PORT}"
else
  HEALTH_BASE_URL="http://127.0.0.1:${PORT}"
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  print_plan
  exit 0
fi

# ---- write .env (0600) without printing secrets ----
mkdir -p "$(dirname "$ENV_FILE")"
POSTGRES_PASSWORD="$(gen_secret 24)"
SESSION_SECRET="$(gen_secret 32)"
ENCRYPTION_KEY="$(gen_secret 32)"
TMP_ENV="${ENV_FILE}.tmp.$$"
trap 'if [[ -n "${TMP_ENV:-}" ]]; then rm -f "$TMP_ENV"; fi' EXIT
(
  umask 077
  cat > "$TMP_ENV" <<EOF
# SPDX-License-Identifier: Apache-2.0
# Generated by deploy/install.sh. Keep this file private (mode 0600).
# Never commit it or paste its contents into issues, chat, or logs.

# --- PostgreSQL (no host port is published; compose network only) ---
POSTGRES_USER=libreschedule
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
POSTGRES_DB=libreschedule
DATABASE_URL=postgresql+psycopg://libreschedule:${POSTGRES_PASSWORD}@postgres:5432/libreschedule

# --- Web / URLs ---
WEB_PORT=${PORT}
BASE_URL=${RESOLVED_URL}
PUBLIC_BASE_URL=${RESOLVED_URL}
APP_VERSION=${APP_VERSION}
LOG_LEVEL=info

# --- TLS (off = HTTP/LAN or external TLS proxy; internal = Caddy local CA) ---
TLS_MODE=${TLS_MODE}
TLS_PORT=${TLS_PORT}
TLS_HOST=${RESOLVED_HOST}
SKIP_PRERENDER=${SKIP_PRERENDER}

# --- Sizing profile: ${PROFILE} ---
# ${PROFILE_DESC}
LIBRESCHEDULE_PROFILE=${PROFILE}
SOLVER_PARALLELISM=${SOLVER_PARALLELISM}
WORKER_POLL_SECONDS=${WORKER_POLL_SECONDS}
JOB_MAX_ATTEMPTS=3

# --- Data retention / uploads / backups ---
UPLOAD_MAX_MB=50
UPLOAD_RETENTION_DAYS=30
BACKUP_DIR=/app/backups
UPLOADS_DIR=/app/data/uploads
BACKUP_RETENTION_DAYS=30

# --- Reserved random secrets for host-side integrations/future modules ---
SESSION_SECRET=${SESSION_SECRET}
ENCRYPTION_KEY=${ENCRYPTION_KEY}

# --- Optional local image overrides (offline bundles use these tags) ---
API_IMAGE=${API_IMAGE:-libreschedule-api:local}
WEB_IMAGE=${WEB_IMAGE:-libreschedule-web:local}

# --- Optional integrations (disabled by default; see .env.example) ---
# UPDATE_CHECK_ENABLED=false
# SMTP_ENABLED=false
# UPDATE_APPLY_ENABLED=false
EOF
)
chmod 600 "$TMP_ENV"
mv -f "$TMP_ENV" "$ENV_FILE"
TMP_ENV=""
unset POSTGRES_PASSWORD SESSION_SECRET ENCRYPTION_KEY
log "wrote $ENV_FILE (mode 0600; generated secrets not displayed)"

# ---- start stack ----
if [[ -n "$OFFLINE" ]]; then
  if ! COMPOSE_IMAGES="$(docker compose "${COMPOSE_ARGS[@]}" config --images 2>/dev/null)"; then
    die "could not enumerate required compose images"
  fi
  MISSING_IMAGES=""
  for img in $COMPOSE_IMAGES; do
    if ! docker image inspect "$img" >/dev/null 2>&1; then
      MISSING_IMAGES="${MISSING_IMAGES}  - ${img}
"
    fi
  done
  if [[ -n "$MISSING_IMAGES" ]]; then
    printf '[install] ERROR: offline bundle did not provide required images:\n%s' "$MISSING_IMAGES" >&2
    die "ensure the bundle contains images matching API_IMAGE/WEB_IMAGE in $ENV_FILE"
  fi
  log "starting stack from loaded images (offline, no build/pull)"
  docker compose "${COMPOSE_ARGS[@]}" up -d --no-build
else
  log "building images and starting stack (online)"
  docker compose "${COMPOSE_ARGS[@]}" up -d --build
fi

# ---- wait for healthz + readyz ----
wait_for_url() {
  local name="$1" url="$2" timeout="$3"
  local deadline now
  deadline=$(( $(date +%s) + timeout ))
  log "waiting for $name ($url, timeout ${timeout}s)"
  while true; do
    if [[ "$TLS_MODE" == "internal" ]]; then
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

if ! wait_for_url "healthz" "${HEALTH_BASE_URL}/healthz" "$HEALTH_TIMEOUT" \
  || ! wait_for_url "readyz" "${HEALTH_BASE_URL}/readyz" "$HEALTH_TIMEOUT"; then
  log "service status:"
  docker compose "${COMPOSE_ARGS[@]}" ps || true
  die "stack did not become healthy within ${HEALTH_TIMEOUT}s; inspect logs with: docker compose -p $PROJECT --env-file $ENV_FILE -f $COMPOSE_FILE logs --tail=100"
fi

# ---- optional backup cron ----
shell_quote() {
  printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

setup_backup_cron() {
  local cron_line compose_flag
  compose_flag="$(shell_quote "$COMPOSE_FILE")"
  cron_line="0 2 * * * cd $(shell_quote "$ROOT_DIR") && mkdir -p backups && docker compose -p $(shell_quote "$PROJECT") --env-file $(shell_quote "$ENV_FILE") -f ${compose_flag}"
  if [[ "$TLS_MODE" == "internal" ]]; then
    cron_line="${cron_line} -f $(shell_quote "$TLS_COMPOSE_FILE")"
  fi
  cron_line="${cron_line} exec -T api bash /app/deploy/backup.sh >> $(shell_quote "$ROOT_DIR/backups/backup-cron.log") 2>&1"
  cron_line="$(printf '%s' "$cron_line" | sed 's/%/\\%/g')"

  if ! command -v crontab >/dev/null 2>&1; then
    warn "crontab not available; add this line manually:"
    printf '%s\n' "$cron_line" >&2
    return 0
  fi
  local existing
  existing="$(crontab -l 2>/dev/null || true)"
  case "$existing" in
    *deploy/backup.sh*)
      log "backup cron line already present in crontab"
      return 0
      ;;
  esac
  if {
    if [[ -n "$existing" ]]; then printf '%s\n' "$existing"; fi
    printf '%s\n' "$cron_line"
  } | crontab -; then
    log "installed daily 02:00 backup cron line (host time)"
  else
    warn "could not update crontab; add this line manually:"
    printf '%s\n' "$cron_line" >&2
  fi
}

if [[ "$WITH_BACKUP_CRON" -eq 1 ]]; then
  setup_backup_cron
fi

# ---- next steps ----
log "install complete"
cat <<EOF
[install] URL: ${RESOLVED_URL}
[install] Create the first administrator (prints a one-time password once):
    cd $(shell_quote "$ROOT_DIR") && ./deploy/init-admin.sh --email admin@example.com --name "Administrator"
[install] Then open ${RESOLVED_URL}, sign in, and complete the setup wizard.
[install] TLS: ${TLS_MODE}$(if [[ "$TLS_MODE" == "internal" ]]; then printf ' (self-signed local CA; see docs/install.md)'; fi)
[install] Logs: docker compose -p $(shell_quote "$PROJECT") --env-file $(shell_quote "$ENV_FILE") -f $(shell_quote "$COMPOSE_FILE") logs -f --tail=100
[install] Backups: docs/backup-restore.md | Upgrade: ./deploy/upgrade.sh --help
EOF
