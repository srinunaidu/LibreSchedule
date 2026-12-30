#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Headless config apply (B10). Usage: deploy/config-apply.sh --file <path> [--dry-run]
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/config-apply.sh --file <config.json|yaml> [--dry-run]

Applies a LibreSchedule declarative config (v1) to the configured database.
Options:
  --file <path>   Path to config file (JSON or YAML). Required.
  --dry-run       Validate and print diff summary; no DB writes.
  -h, --help      Show this help.
USAGE
}

FILE=""
DRY_RUN=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --file) FILE="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN="--dry-run"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$FILE" ]]; then
  echo "--file is required" >&2
  usage >&2
  exit 2
fi

# Resolve relative --file against the caller's CWD before cd'ing into backend.
if [[ "$FILE" != /* ]]; then
  FILE="$(pwd)/$FILE"
fi

# Run via backend venv/python if available, else system python.
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -x "$ROOT_DIR/backend/.venv/bin/python" ]]; then
  PY="$ROOT_DIR/backend/.venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi

cd "$ROOT_DIR/backend"
export PYTHONPATH="$ROOT_DIR/backend${PYTHONPATH:+:$PYTHONPATH}"
exec "$PY" -m libreschedule.setup apply --file "$FILE" $DRY_RUN
