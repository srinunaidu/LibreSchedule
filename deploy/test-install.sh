#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Install/upgrade smoke harness (B26/B27).
# Fast local checks run anywhere (macOS/Linux, no Docker daemon needed):
#   bash -n, --help, error paths, dry-run plans, YAML validation, offline
#   bundle validation. The live compose smoke is opt-in (RUN_LIVE_INSTALL=1)
#   and is skipped when Docker is unavailable or SKIP_LIVE=1.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/test-install.sh [--dry-run] [--help]

Runs the local install/upgrade smoke checks and prints concise PASS/FAIL lines.

Environment:
  SKIP_LIVE=1         Always skip the live compose install smoke
  RUN_LIVE_INSTALL=1  Enable the live compose install smoke (builds the stack,
                      waits for /healthz+/readyz, runs init-admin, tears down);
                      still skipped if Docker is unavailable
  LIVE_PORT=<port>    Host port for the live smoke (default: 18080)

Flags:
  --dry-run           Skip the live smoke (same as SKIP_LIVE=1)
  -h, --help          Show this help
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DRY_RUN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

PASS=0
FAIL=0
SKIP=0
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/libreschedule-test-install.XXXXXX")"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

pass() { PASS=$((PASS + 1)); printf 'PASS: %s\n' "$*"; }
fail() { FAIL=$((FAIL + 1)); printf 'FAIL: %s\n' "$*" >&2; }
skip() { SKIP=$((SKIP + 1)); printf 'SKIP: %s\n' "$*"; }

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

run_ok() {
  local desc="$1"
  shift
  if "$@" >"$TMP_DIR/out" 2>"$TMP_DIR/err"; then
    pass "$desc"
  else
    fail "$desc (exit $?): $(tail -n 5 "$TMP_DIR/err" 2>/dev/null | tr '\n' ' ')"
  fi
}

run_ok_contains() {
  local desc="$1" needle="$2"
  shift 2
  if "$@" >"$TMP_DIR/out" 2>"$TMP_DIR/err"; then
    if grep -Fq -- "$needle" "$TMP_DIR/out" "$TMP_DIR/err"; then
      pass "$desc"
    else
      fail "$desc (output missing: $needle)"
    fi
  else
    fail "$desc (exit $?): $(tail -n 5 "$TMP_DIR/err" 2>/dev/null | tr '\n' ' ')"
  fi
}

expect_fail_contains() {
  local desc="$1" needle="$2"
  shift 2
  local rc out
  set +e
  out="$("$@" 2>&1)"
  rc=$?
  set -e
  if [[ "$rc" -eq 0 ]]; then
    fail "$desc (expected non-zero exit, got 0)"
    return
  fi
  case "$out" in
    *"$needle"*) pass "$desc" ;;
    *) fail "$desc (missing expected message: $needle)" ;;
  esac
}

# ---- 1. bash -n on shell scripts ----
SCRIPTS=(
  deploy/backup.sh
  deploy/restore.sh
  deploy/config-apply.sh
  deploy/auto-deploy.sh
  deploy/updater.sh
  deploy/install.sh
  deploy/upgrade.sh
  deploy/offline-bundle.sh
  deploy/load-offline.sh
  deploy/init-admin.sh
  deploy/test-install.sh
  scripts/check_docs.sh
)
for s in "${SCRIPTS[@]}"; do
  if [[ -f "$ROOT_DIR/$s" ]] && bash -n "$ROOT_DIR/$s" >/dev/null 2>&1; then
    pass "bash -n $s"
  else
    fail "bash -n $s"
  fi
done

# ---- 2. --help for all scripts ----
HELP_SCRIPTS=(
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
for s in "${HELP_SCRIPTS[@]}"; do
  run_ok "--help $s" bash "$ROOT_DIR/$s" --help
done

# ---- 3. config-apply / backup / restore error paths (no DB required) ----
expect_fail_contains "backup.sh requires DATABASE_URL" "DATABASE_URL is required" \
  env -u DATABASE_URL bash "$ROOT_DIR/deploy/backup.sh"
expect_fail_contains "restore.sh requires a backup dir" "Usage:" \
  bash "$ROOT_DIR/deploy/restore.sh"
expect_fail_contains "restore.sh rejects missing backup dir" "backup dir not found" \
  bash "$ROOT_DIR/deploy/restore.sh" "$TMP_DIR/does-not-exist" --database-url "postgresql://user:pass@127.0.0.1:5432/none"
expect_fail_contains "config-apply.sh requires --file" "--file is required" \
  bash "$ROOT_DIR/deploy/config-apply.sh"

PYTHON_BIN=""
if [[ -x "$ROOT_DIR/backend/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/backend/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
fi

if [[ -n "$PYTHON_BIN" ]] && "$PYTHON_BIN" -c 'import libreschedule' >/dev/null 2>&1; then
  # Run from backend so the package is importable if the checkout is not installed.
  if (cd "$ROOT_DIR/backend" && "$PYTHON_BIN" -c 'import libreschedule' >/dev/null 2>&1); then
    expect_fail_contains "config-apply.sh rejects missing config file" "file not found" \
      env PYTHONPATH="$ROOT_DIR/backend" PYTHON="$PYTHON_BIN" \
      bash "$ROOT_DIR/deploy/config-apply.sh" --file "$TMP_DIR/missing-config.json" --dry-run
  else
    skip "config-apply.sh missing-file check (libreschedule package not importable)"
  fi
else
  skip "config-apply.sh missing-file check (no python with libreschedule)"
fi

# ---- 4. YAML validation (compose + TLS override) ----
if [[ -n "$PYTHON_BIN" ]] && "$PYTHON_BIN" -c 'import yaml' >/dev/null 2>&1; then
  if "$PYTHON_BIN" - "$ROOT_DIR" <<'PY'
import pathlib
import sys

import yaml

root = pathlib.Path(sys.argv[1])
base = yaml.safe_load((root / "deploy/docker-compose.yml").read_text(encoding="utf-8"))
tls = yaml.safe_load((root / "deploy/docker-compose.tls.yml").read_text(encoding="utf-8"))
assert isinstance(base, dict) and isinstance(base.get("services"), dict)
assert isinstance(tls, dict) and isinstance(tls.get("services"), dict)
assert "web" in base["services"] and "web" in tls["services"]
caddy_tls = (root / "deploy/Caddyfile.lan-tls").read_text(encoding="utf-8")
assert "tls internal" in caddy_tls
assert "redir https://" in caddy_tls
tls_web = tls["services"]["web"]
assert any("TLS_PORT" in str(p) for p in tls_web.get("ports", []))
assert any("Caddyfile.lan-tls" in str(v) for v in tls_web.get("volumes", []))
PY
  then
    pass "compose YAML valid (default + docker-compose.tls.yml override)"
  else
    fail "compose YAML validation"
  fi
else
  skip "compose YAML validation (PyYAML not available)"
fi

# ---- 5. dry-run plans (no writes, no Docker daemon needed) ----
run_ok "install.sh --dry-run (HTTP/LAN small)" \
  bash "$ROOT_DIR/deploy/install.sh" --dry-run \
  --env-file "$TMP_DIR/install.env" --port 18080 --profile small \
  --base-url "http://localhost:18080" --skip-prerender --with-backup-cron
if [[ ! -e "$TMP_DIR/install.env" ]]; then
  pass "install.sh --dry-run wrote no env file"
else
  fail "install.sh --dry-run wrote an env file"
fi

run_ok_contains "install.sh --dry-run (internal TLS large)" "https://example.lan" \
  bash "$ROOT_DIR/deploy/install.sh" --dry-run \
  --env-file "$TMP_DIR/install-tls.env" --domain example.lan --tls internal \
  --tls-port 18443 --profile large --skip-prerender

printf 'dummy-existing=1\n' > "$TMP_DIR/existing.env"
expect_fail_contains "install.sh refuses to overwrite existing .env without --force" "refusing to overwrite" \
  bash "$ROOT_DIR/deploy/install.sh" --dry-run --env-file "$TMP_DIR/existing.env" --port 18080
run_ok "install.sh --dry-run --force (existing env backup plan)" \
  bash "$ROOT_DIR/deploy/install.sh" --dry-run --force --env-file "$TMP_DIR/existing.env" --port 18080
if [[ "$(cat "$TMP_DIR/existing.env")" == "dummy-existing=1" ]]; then
  pass "install.sh --dry-run does not modify existing env file"
else
  fail "install.sh --dry-run modified existing env file"
fi

printf 'WEB_PORT=18080\nTLS_MODE=off\nBACKUP_RETENTION_DAYS=30\n' > "$TMP_DIR/upgrade.env"
run_ok "offline-bundle.sh --dry-run" \
  bash "$ROOT_DIR/deploy/offline-bundle.sh" --dry-run \
  --env-file "$TMP_DIR/upgrade.env" --output "$TMP_DIR/offline.tar.gz"
if [[ ! -e "$TMP_DIR/offline.tar.gz" ]]; then
  pass "offline-bundle.sh --dry-run wrote no bundle"
else
  fail "offline-bundle.sh --dry-run wrote a bundle"
fi

run_ok_contains "upgrade.sh --dry-run skips backup only with --skip-backup" "SKIPPED" \
  bash "$ROOT_DIR/deploy/upgrade.sh" --dry-run \
  --env-file "$TMP_DIR/upgrade.env" --app-dir "$ROOT_DIR" --project smoke --skip-backup
run_ok_contains "upgrade.sh --dry-run plans mandatory backup" "backup.sh" \
  bash "$ROOT_DIR/deploy/upgrade.sh" --dry-run \
  --env-file "$TMP_DIR/upgrade.env" --app-dir "$ROOT_DIR" --project smoke

# ---- 6. offline bundle/load validation (synthetic bundle) ----
if [[ -n "$PYTHON_BIN" ]]; then
  BUNDLE_STAGE="$TMP_DIR/bundle-stage"
  mkdir -p "$BUNDLE_STAGE"
  printf 'fake-image-tar-for-validation\n' > "$BUNDLE_STAGE/images.tar"
  TAR_SHA="$(sha256_file "$BUNDLE_STAGE/images.tar")"
  TAR_SIZE="$(wc -c < "$BUNDLE_STAGE/images.tar" | tr -d ' ')"
  "$PYTHON_BIN" - "$BUNDLE_STAGE/manifest.json" "$TAR_SHA" "$TAR_SIZE" <<'PY'
import json
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
sha, size = sys.argv[2], int(sys.argv[3])
manifest = {
    "format": 1,
    "git_sha": "smoke",
    "version": "0.0.0-smoke",
    "created_at": "2026-01-01T00:00:00Z",
    "image_tar_sha256": sha,
    "images": [{"name": "libreschedule-api:local", "id": "sha256:smoke"}],
    "files": {"images.tar": {"sha256": sha, "size_bytes": size}},
}
path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
  MANIFEST_SHA="$(sha256_file "$BUNDLE_STAGE/manifest.json")"
  printf '%s  images.tar\n%s  manifest.json\n' "$TAR_SHA" "$MANIFEST_SHA" > "$BUNDLE_STAGE/SHA256SUMS"
  (cd "$BUNDLE_STAGE" && tar -czf "$TMP_DIR/sample-bundle.tar.gz" manifest.json SHA256SUMS images.tar)

  run_ok "load-offline.sh --verify-only accepts valid bundle" \
    bash "$ROOT_DIR/deploy/load-offline.sh" --verify-only "$TMP_DIR/sample-bundle.tar.gz"
  run_ok "install.sh --dry-run --offline validates bundle" \
    bash "$ROOT_DIR/deploy/install.sh" --dry-run --offline "$TMP_DIR/sample-bundle.tar.gz" \
    --env-file "$TMP_DIR/offline-install.env" --port 18081 --profile small
  run_ok_contains "upgrade.sh --dry-run --offline plans load + no-build" "up -d --no-build" \
    bash "$ROOT_DIR/deploy/upgrade.sh" --dry-run --offline "$TMP_DIR/sample-bundle.tar.gz" \
    --env-file "$TMP_DIR/upgrade.env" --app-dir "$ROOT_DIR" --project smoke --skip-backup
  run_ok_contains "upgrade.sh --dry-run --tag plans pinned pull" "API_IMAGE=libreschedule-api:v9.9.9" \
    bash "$ROOT_DIR/deploy/upgrade.sh" --dry-run --tag v9.9.9 \
    --env-file "$TMP_DIR/upgrade.env" --app-dir "$ROOT_DIR" --project smoke --skip-backup

  # Tampered bundle must be rejected before any load.
  TAMPER_STAGE="$TMP_DIR/tamper-stage"
  cp -R "$BUNDLE_STAGE" "$TAMPER_STAGE"
  printf 'tampered\n' >> "$TAMPER_STAGE/images.tar"
  (cd "$TAMPER_STAGE" && tar -czf "$TMP_DIR/tampered-bundle.tar.gz" manifest.json SHA256SUMS images.tar)
  expect_fail_contains "load-offline.sh rejects tampered bundle" "FAILED" \
    bash "$ROOT_DIR/deploy/load-offline.sh" --verify-only "$TMP_DIR/tampered-bundle.tar.gz"
else
  skip "offline bundle validation (no python3 for synthetic manifest)"
fi

# ---- 7. optional live compose smoke ----
live_skip_reason=""
if [[ "$DRY_RUN" -eq 1 || "${SKIP_LIVE:-0}" = "1" ]]; then
  live_skip_reason="SKIP_LIVE/--dry-run set"
elif [[ "${RUN_LIVE_INSTALL:-0}" != "1" ]]; then
  live_skip_reason="live smoke not enabled (set RUN_LIVE_INSTALL=1)"
elif ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  live_skip_reason="docker/docker compose unavailable"
elif ! docker info >/dev/null 2>&1; then
  live_skip_reason="docker daemon unavailable"
fi

if [[ -n "$live_skip_reason" ]]; then
  skip "live compose install smoke ($live_skip_reason)"
else
  LIVE_PORT="${LIVE_PORT:-18080}"
  LIVE_PROJECT="libreschedule-smoke-$$"
  LIVE_DIR="$TMP_DIR/live"
  mkdir -p "$LIVE_DIR"
  LIVE_COMPOSE_ARGS=(-p "$LIVE_PROJECT" --env-file "$LIVE_DIR/.env" -f "$ROOT_DIR/deploy/docker-compose.yml")
  live_cleanup() {
    docker compose "${LIVE_COMPOSE_ARGS[@]}" down -v >/dev/null 2>&1 || true
  }
  live_ok=1
  if ! bash "$ROOT_DIR/deploy/install.sh" --project "$LIVE_PROJECT" --env-file "$LIVE_DIR/.env" \
      --port "$LIVE_PORT" --profile small --skip-prerender --health-timeout 420 >"$LIVE_DIR/install.log" 2>&1; then
    live_ok=0
    tail -n 20 "$LIVE_DIR/install.log" >&2 || true
  fi
  if [[ "$live_ok" -eq 1 ]]; then
    for path in healthz readyz; do
      if ! curl -fsS --max-time 5 "http://127.0.0.1:${LIVE_PORT}/${path}" >/dev/null 2>&1; then
        live_ok=0
      fi
    done
  fi
  if [[ "$live_ok" -eq 1 ]]; then
    if ! bash "$ROOT_DIR/deploy/init-admin.sh" --project "$LIVE_PROJECT" --env-file "$LIVE_DIR/.env" \
        --email smoke-admin@example.com --name "Smoke Admin" \
        --password-file "$LIVE_DIR/admin.pw" >"$LIVE_DIR/init-admin.log" 2>&1; then
      live_ok=0
      tail -n 20 "$LIVE_DIR/init-admin.log" >&2 || true
    elif [[ ! -s "$LIVE_DIR/admin.pw" ]] || [[ "$(stat -c '%a' "$LIVE_DIR/admin.pw" 2>/dev/null || stat -f '%Lp' "$LIVE_DIR/admin.pw")" != "600" ]]; then
      live_ok=0
    fi
  fi
  live_cleanup
  if [[ "$live_ok" -eq 1 ]]; then
    pass "live compose install smoke (port $LIVE_PORT, healthz+readyz+init-admin)"
  else
    fail "live compose install smoke"
  fi
fi

printf '\nSummary: %d passed, %d failed, %d skipped\n' "$PASS" "$FAIL" "$SKIP"
if [[ "$FAIL" -gt 0 ]]; then
  exit 1
fi
exit 0
