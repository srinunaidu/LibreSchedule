#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fail=0

need_file() {
  if [[ ! -f "$ROOT/$1" ]]; then
    echo "MISSING: $1" >&2
    fail=1
  else
    echo "OK: $1"
  fi
}

need_cmd() {
  if [[ ! -e "$ROOT/$1" ]]; then
    echo "MISSING command/path: $1" >&2
    fail=1
  else
    echo "OK: $1"
  fi
}

# B11-required docs
need_file "docs/backup-restore.md"

# Scripts referenced by docs/ops
need_cmd "deploy/backup.sh"
need_cmd "deploy/restore.sh"
need_cmd "deploy/config-apply.sh"

# sanity: referenced scripts are executable / have --help
bash "$ROOT/deploy/backup.sh" --help >/dev/null
bash "$ROOT/deploy/restore.sh" --help >/dev/null
bash "$ROOT/deploy/config-apply.sh" --help >/dev/null

exit $fail
