#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Documentation and deploy-script contract check (AC-25).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fail=0

need_file() {
  if [[ ! -s "$ROOT/$1" ]]; then
    echo "MISSING or empty: $1" >&2
    fail=1
  else
    echo "OK: $1"
  fi
}

need_cmd() {
  if [[ ! -x "$ROOT/$1" ]]; then
    echo "MISSING or not executable: $1" >&2
    fail=1
  else
    echo "OK: $1"
  fi
}

check_bash_n() {
  if bash -n "$ROOT/$1" >/dev/null 2>&1; then
    echo "OK: bash -n $1"
  else
    echo "FAIL: bash -n $1" >&2
    fail=1
  fi
}

check_help() {
  if bash "$ROOT/$1" --help >/dev/null 2>&1; then
    echo "OK: --help $1"
  else
    echo "FAIL: --help $1" >&2
    fail=1
  fi
}

# Required docs (install, operations, admin/user, API, upgrade, backup)
for doc in \
  docs/index.md \
  docs/README.md \
  docs/install.md \
  docs/quickstart.md \
  docs/upgrade.md \
  docs/runbook.md \
  docs/admin-guide.md \
  docs/user-guide.md \
  docs/api.md \
  docs/backup-restore.md
do
  need_file "$doc"
done

# Deploy scripts referenced by docs (must exist, be executable, pass bash -n and --help)
DEPLOY_SCRIPTS=(
  deploy/backup.sh
  deploy/restore.sh
  deploy/config-apply.sh
  deploy/install.sh
  deploy/upgrade.sh
  deploy/offline-bundle.sh
  deploy/load-offline.sh
  deploy/init-admin.sh
  deploy/test-install.sh
)
for script in "${DEPLOY_SCRIPTS[@]}"; do
  need_cmd "$script"
  check_bash_n "$script"
done

# --help check for the scripts required by the install/upgrade/docs contract
for script in \
  deploy/backup.sh \
  deploy/restore.sh \
  deploy/config-apply.sh \
  deploy/install.sh \
  deploy/upgrade.sh \
  deploy/offline-bundle.sh \
  deploy/init-admin.sh \
  deploy/test-install.sh
do
  check_help "$script"
done

check_bash_n "scripts/check_docs.sh"

# Optional static support files
need_file "deploy/docker-compose.yml"
need_file "deploy/docker-compose.tls.yml"
need_file "deploy/Caddyfile"
need_file "deploy/Caddyfile.lan-tls"
need_file ".env.example"

if [[ "$fail" -ne 0 ]]; then
  echo "check_docs: FAILED" >&2
  exit 1
fi
echo "check_docs: OK"
