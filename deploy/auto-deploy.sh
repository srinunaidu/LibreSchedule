#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Safe auto-deploy for a single-host LibreSchedule install (B05 compose stack).
# Fetches + fast-forwards a clean checkout, pulls/builds images, starts the
# stack, and waits for /healthz and /readyz. Never prints secret values.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/auto-deploy.sh [options]

Safe deploy: git fetch/pull --ff-only (clean tree only), docker compose pull/up,
then wait for /healthz and /readyz.

Options:
  --env-file <path>       Compose env file (required; contents never printed)
  --project <name>        Docker Compose project name (or PROJECT)
  --compose-file <path>   Compose file (default: deploy/docker-compose.yml)
  --app-dir <path>        Repo root / working dir (default: repo root)
  --health-timeout <sec>  Seconds to wait for health endpoints (default: 120)
  --dry-run               Print actions without executing them
  -h, --help              Show this help

Environment (flags override): PROJECT, ENV_FILE, COMPOSE_FILE, APP_DIR,
  HEALTH_TIMEOUT, WEB_PORT.
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PROJECT="${PROJECT:-}"
ENV_FILE="${ENV_FILE:-}"
COMPOSE_FILE="${COMPOSE_FILE:-deploy/docker-compose.yml}"
APP_DIR="${APP_DIR:-$ROOT_DIR}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file) ENV_FILE="${2:-}"; shift 2 ;;
    --project) PROJECT="${2:-}"; shift 2 ;;
    --compose-file) COMPOSE_FILE="${2:-}"; shift 2 ;;
    --app-dir) APP_DIR="${2:-}"; shift 2 ;;
    --health-timeout) HEALTH_TIMEOUT="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

log() { printf '[auto-deploy] %s\n' "$*"; }
die() { printf '[auto-deploy] ERROR: %s\n' "$*" >&2; exit 1; }

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  log "run: $*"
  "$@"
}

# Resolve relative paths against the caller's CWD before cd'ing.
CALLER_PWD="$(pwd)"
resolve_path() {
  local p="$1"
  if [[ -z "$p" ]]; then
    printf ''
  elif [[ "$p" == /* ]]; then
    printf '%s' "$p"
  else
    printf '%s/%s' "$CALLER_PWD" "$p"
  fi
}

if [[ -n "$ENV_FILE" ]]; then ENV_FILE="$(resolve_path "$ENV_FILE")"; fi
if [[ -n "$APP_DIR" ]]; then APP_DIR="$(resolve_path "$APP_DIR")"; fi
if [[ -n "$COMPOSE_FILE" && "$COMPOSE_FILE" != /* ]]; then
  # Compose file is resolved relative to APP_DIR when relative.
  COMPOSE_FILE="$APP_DIR/$COMPOSE_FILE"
fi

[[ -n "$PROJECT" ]] || die "--project / PROJECT is required"
[[ -n "$ENV_FILE" ]] || die "--env-file / ENV_FILE is required"
[[ -d "$APP_DIR" ]] || die "APP_DIR does not exist: $APP_DIR"
if [[ "$DRY_RUN" -eq 0 ]]; then
  [[ -f "$ENV_FILE" ]] || die "env file not found: $ENV_FILE"
  [[ -f "$COMPOSE_FILE" ]] || die "compose file not found: $COMPOSE_FILE"
fi

# Read WEB_PORT from env file if possible (value only; never print file contents).
web_port="${WEB_PORT:-}"
if [[ -z "$web_port" && -n "$ENV_FILE" && -f "$ENV_FILE" ]]; then
  web_port="$(grep -E '^[[:space:]]*WEB_PORT=' "$ENV_FILE" | tail -n1 | sed -E 's/^[[:space:]]*WEB_PORT=//; s/[[:space:]]*(#.*)?$//' | tr -d '"' | tr -d "'" || true)"
fi
web_port="${web_port:-8080}"
case "$web_port" in
  ''|*[!0-9]*) die "WEB_PORT must be a numeric port" ;;
esac

cd "$APP_DIR"

if [[ "$DRY_RUN" -eq 1 ]]; then
  log "dry-run: no changes will be made"
  log "app dir: $APP_DIR"
  log "project: $PROJECT"
  log "compose file: $COMPOSE_FILE"
  log "env file: (path provided, contents not shown)"
  log "web port: $web_port"
fi

# Refuse to pull over local changes.
if [[ -n "$(git status --porcelain --untracked-files=normal 2>/dev/null || true)" ]]; then
  die "working tree is dirty; refusing to deploy (commit/stash/clean first)"
fi

run git fetch --prune
run git pull --ff-only

# Pull images when a registry image is used; ignore failures for local-only builds.
if [[ "$DRY_RUN" -eq 1 ]]; then
  printf '[dry-run] docker compose -p %q --env-file <env-file> -f %q pull || true\n' "$PROJECT" "$COMPOSE_FILE"
  printf '[dry-run] docker compose -p %q --env-file <env-file> -f %q up -d --build\n' "$PROJECT" "$COMPOSE_FILE"
else
  log "run: docker compose pull (best effort)"
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" pull || true
  log "run: docker compose up -d --build"
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build
fi

wait_for_url() {
  local name="$1" url="$2" timeout="$3"
  local deadline=$(( $(date +%s) + timeout ))
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] wait for %s (%s) timeout=%ss\n' "$name" "$url" "$timeout"
    return 0
  fi
  log "waiting for $name: $url (timeout ${timeout}s)"
  while true; do
    if curl -fsS --max-time 5 "$url" >/dev/null 2>&1; then
      log "$name: ok"
      return 0
    fi
    if [[ "$(date +%s)" -ge "$deadline" ]]; then
      die "timed out waiting for $name ($url)"
    fi
    sleep 2
  done
}

wait_for_url "healthz" "http://localhost:${web_port}/healthz" "$HEALTH_TIMEOUT"
wait_for_url "readyz" "http://localhost:${web_port}/readyz" "$HEALTH_TIMEOUT"

sha="$(git rev-parse HEAD)"
log "deployed sha: $sha"
printf 'DEPLOYED_SHA=%s\n' "$sha"
