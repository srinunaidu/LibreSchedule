#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Create the first LibreSchedule Admin via the running api container (B26).
# The admin is active, role=admin, must_change_password=true, and audited via
# the existing `user.create` audit helper. Passwords are never logged.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/init-admin.sh --email <email> [options]

Creates the first Admin user by running:
  docker compose ... exec -T api python -m libreschedule.bootstrap_admin ...

Options:
  --email <email>          Admin email (required)
  --name <name>            Display name (default: Administrator)
  --password-file <path>   If <path> exists, read the password from it (mode
                           0600 recommended). If it does not exist, a strong
                           one-time password is generated and written to
                           <path> with mode 0600 instead of being printed.
  --allow-second-admin     Allow creating another Admin when one already exists
  --project <name>         Docker Compose project name (default: libreschedule)
  --env-file <path>        Compose env file (default: <repo>/.env)
  --compose-file <path>    Compose file (default: <repo>/deploy/docker-compose.yml)
  -h, --help               Show this help

Without --password-file, a strong one-time password is generated and printed
to stdout ONCE. The user must change it at first login. No password is ever
written to logs, the env file, or the database in plaintext.
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CALLER_PWD="$(pwd)"

PROJECT="${PROJECT:-libreschedule}"
ENV_FILE="${ENV_FILE:-$ROOT_DIR/.env}"
ENV_FILE_CUSTOM=0
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT_DIR/deploy/docker-compose.yml}"
COMPOSE_FILE_CUSTOM=0
EMAIL=""
NAME="Administrator"
PASSWORD_FILE=""
ALLOW_SECOND_ADMIN=0

log() { printf '[init-admin] %s\n' "$*"; }
die() { printf '[init-admin] ERROR: %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --email) EMAIL="${2:?--email requires a value}"; shift 2 ;;
    --name) NAME="${2:?--name requires a value}"; shift 2 ;;
    --password-file) PASSWORD_FILE="${2:?--password-file requires a path}"; shift 2 ;;
    --allow-second-admin) ALLOW_SECOND_ADMIN=1; shift ;;
    --project) PROJECT="${2:?--project requires a name}"; shift 2 ;;
    --env-file) ENV_FILE="${2:?--env-file requires a path}"; ENV_FILE_CUSTOM=1; shift 2 ;;
    --compose-file) COMPOSE_FILE="${2:?--compose-file requires a path}"; COMPOSE_FILE_CUSTOM=1; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$EMAIL" ]]; then
  echo "ERROR: --email is required" >&2
  usage >&2
  exit 2
fi
if [[ -z "$NAME" ]]; then NAME="Administrator"; fi

if [[ "$ENV_FILE_CUSTOM" -eq 1 && "$ENV_FILE" != /* ]]; then ENV_FILE="$CALLER_PWD/$ENV_FILE"; fi
if [[ "$COMPOSE_FILE_CUSTOM" -eq 1 && "$COMPOSE_FILE" != /* ]]; then COMPOSE_FILE="$CALLER_PWD/$COMPOSE_FILE"; fi
if [[ -n "$PASSWORD_FILE" && "$PASSWORD_FILE" != /* ]]; then PASSWORD_FILE="$CALLER_PWD/$PASSWORD_FILE"; fi

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  die "docker with the Compose v2 plugin is required"
fi
[[ -f "$ENV_FILE" ]] || die "env file not found: $ENV_FILE"
[[ -f "$COMPOSE_FILE" ]] || die "compose file not found: $COMPOSE_FILE"

gen_password() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 24
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'import secrets; print(secrets.token_urlsafe(24))'
  else
    local raw clean
    raw="$(head -c 48 /dev/urandom | base64 | tr -d '\n')"
    clean="$(printf '%s' "$raw" | LC_ALL=C tr -dc 'A-Za-z0-9')"
    printf '%s' "${clean:0:32}"
  fi
}

MODE="print"
PASSWORD=""
PW_WRITTEN_FILE=""
RESULT_FILE=""
ERR_FILE=""
SUCCESS=0

cleanup() {
  if [[ -n "${RESULT_FILE:-}" ]]; then rm -f "$RESULT_FILE"; fi
  if [[ -n "${ERR_FILE:-}" ]]; then rm -f "$ERR_FILE"; fi
  if [[ "${SUCCESS:-0}" -ne 1 && -n "${PW_WRITTEN_FILE:-}" ]]; then
    rm -f "$PW_WRITTEN_FILE"
  fi
}
trap cleanup EXIT

if [[ -n "$PASSWORD_FILE" && -e "$PASSWORD_FILE" ]]; then
  [[ -f "$PASSWORD_FILE" ]] || die "password file path is not a regular file: $PASSWORD_FILE"
  PASSWORD="$(cat "$PASSWORD_FILE")"
  if [[ -z "$PASSWORD" ]]; then die "password file is empty: $PASSWORD_FILE"; fi
  MODE="input"
else
  PASSWORD="$(gen_password)"
  if [[ -z "$PASSWORD" ]]; then die "could not generate a random password"; fi
  if [[ -n "$PASSWORD_FILE" ]]; then
    PARENT_DIR="$(dirname "$PASSWORD_FILE")"
    [[ -d "$PARENT_DIR" ]] || die "parent directory does not exist: $PARENT_DIR"
    if ! (umask 077; set -C; printf '%s\n' "$PASSWORD" > "$PASSWORD_FILE"); then
      die "could not write password file (refusing to overwrite existing file): $PASSWORD_FILE"
    fi
    chmod 600 "$PASSWORD_FILE"
    PW_WRITTEN_FILE="$PASSWORD_FILE"
    MODE="output"
  fi
fi

COMPOSE_ARGS=(-p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE")
RESULT_FILE="$(mktemp "${TMPDIR:-/tmp}/libreschedule-init-admin.out.XXXXXX")"
ERR_FILE="$(mktemp "${TMPDIR:-/tmp}/libreschedule-init-admin.err.XXXXXX")"

ADMIN_ARGS=(python -m libreschedule.bootstrap_admin --email "$EMAIL" --name "$NAME" --password-stdin)
if [[ "$ALLOW_SECOND_ADMIN" -eq 1 ]]; then
  ADMIN_ARGS+=(--allow-second-admin)
fi

log "creating admin user $EMAIL via compose service api"
if ! printf '%s\n' "$PASSWORD" | docker compose "${COMPOSE_ARGS[@]}" exec -T api "${ADMIN_ARGS[@]}" >"$RESULT_FILE" 2>"$ERR_FILE"; then
  if [[ -s "$ERR_FILE" ]]; then cat "$ERR_FILE" >&2 || true; fi
  die "admin bootstrap failed (no admin was created; the api container must be running and migrated)"
fi
if [[ -s "$RESULT_FILE" ]]; then cat "$RESULT_FILE"; fi

SUCCESS=1
case "$MODE" in
  print)
    printf '\n[init-admin] One-time password for %s (shown ONCE; change at first login):\n%s\n' "$EMAIL" "$PASSWORD"
    ;;
  output)
    log "admin created; one-time password written to $PASSWORD_FILE (mode 0600; change at first login)"
    ;;
  input)
    log "admin created using the password from $PASSWORD_FILE (not displayed)"
    ;;
esac
unset PASSWORD
