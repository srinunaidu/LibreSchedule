#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Verify and load a LibreSchedule offline bundle created by deploy/offline-bundle.sh.
# Validation (manifest + SHA256SUMS) happens before any Docker image is loaded.
# Never needs network access.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/load-offline.sh [--verify-only] [--dry-run] <bundle.tar.gz>

Validates an offline bundle (manifest.json, images.tar, SHA256SUMS) and loads
the Docker images with `docker load` (no network pull/build).

Options:
  --verify-only   Validate the bundle and exit without loading images
  --dry-run       Print the actions without loading images (still verifies)
  -h, --help      Show this help

Bundle format (created by deploy/offline-bundle.sh):
  manifest.json   git sha, version, created_at, image names/digests, tar sha256
  SHA256SUMS      sha256 checksums for images.tar and manifest.json
  images.tar      `docker save` archive for api, web, postgres and caddy images
USAGE
}

VERIFY_ONLY=0
DRY_RUN=0
BUNDLE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --verify-only) VERIFY_ONLY=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
    *)
      if [[ -z "$BUNDLE" ]]; then BUNDLE="$1"; shift
      else echo "Unexpected argument: $1" >&2; usage >&2; exit 2; fi
      ;;
  esac
done

if [[ -z "$BUNDLE" ]]; then
  echo "ERROR: bundle path is required" >&2
  usage >&2
  exit 2
fi
if [[ ! -f "$BUNDLE" ]]; then
  echo "ERROR: bundle not found: $BUNDLE" >&2
  exit 2
fi

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/libreschedule-offline.XXXXXX")"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "offline-bundle: inspecting $BUNDLE"
# Reject absolute or parent-traversing members before extracting.
if tar -tzf "$BUNDLE" | grep -Eq '(^/|(^|/)\.\.(/|$))'; then
  echo "ERROR: bundle contains unsafe paths" >&2
  exit 1
fi
tar -xzf "$BUNDLE" -C "$TMP_DIR"

for f in manifest.json SHA256SUMS images.tar; do
  if [[ ! -f "$TMP_DIR/$f" ]]; then
    echo "ERROR: bundle is missing $f" >&2
    exit 1
  fi
done

echo "offline-bundle: verifying SHA256SUMS"
if command -v sha256sum >/dev/null 2>&1; then
  (cd "$TMP_DIR" && sha256sum -c SHA256SUMS)
else
  (cd "$TMP_DIR" && shasum -a 256 -c SHA256SUMS)
fi

ACTUAL_TAR_SHA="$(sha256_file "$TMP_DIR/images.tar")"
if ! grep -q "$ACTUAL_TAR_SHA" "$TMP_DIR/manifest.json"; then
  echo "ERROR: images.tar sha256 does not match manifest.json" >&2
  exit 1
fi
if ! grep -q '"images"' "$TMP_DIR/manifest.json" || ! grep -q '"git_sha"' "$TMP_DIR/manifest.json"; then
  echo "ERROR: manifest.json is missing required fields" >&2
  exit 1
fi

# When python3 is available, validate the manifest structure and checksum link.
if command -v python3 >/dev/null 2>&1; then
  python3 - "$TMP_DIR/manifest.json" "$TMP_DIR/images.tar" <<'PY'
import hashlib
import json
import pathlib
import sys

manifest_path = pathlib.Path(sys.argv[1])
tar_path = pathlib.Path(sys.argv[2])
try:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
except Exception as exc:  # noqa: BLE001
    print(f"ERROR: manifest.json is not valid JSON: {exc}", file=sys.stderr)
    raise SystemExit(1)
if not isinstance(manifest, dict):
    print("ERROR: manifest.json must be a JSON object", file=sys.stderr)
    raise SystemExit(1)
for key in ("git_sha", "version", "created_at", "image_tar_sha256", "images"):
    if key not in manifest:
        print(f"ERROR: manifest.json missing key: {key}", file=sys.stderr)
        raise SystemExit(1)
if not isinstance(manifest.get("images"), list) or not manifest["images"]:
    print("ERROR: manifest.json has no images", file=sys.stderr)
    raise SystemExit(1)
files = manifest.get("files")
if not isinstance(files, dict) or "images.tar" not in files:
    print("ERROR: manifest.json missing files.images.tar", file=sys.stderr)
    raise SystemExit(1)
hasher = hashlib.sha256()
with tar_path.open("rb") as handle:
    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
        hasher.update(chunk)
actual = hasher.hexdigest()
if files["images.tar"].get("sha256") != actual or manifest.get("image_tar_sha256") != actual:
    print("ERROR: manifest image tar sha256 mismatch", file=sys.stderr)
    raise SystemExit(1)
print(f"offline-bundle: manifest ok (version={manifest['version']}, git_sha={manifest['git_sha']}, images={len(manifest['images'])})")
PY
fi

echo "offline-bundle: verified $BUNDLE"

if [[ "$VERIFY_ONLY" -eq 1 ]]; then
  exit 0
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  printf '[dry-run] docker load -i %s\n' "$TMP_DIR/images.tar"
  echo "offline-bundle: dry-run complete (no images loaded)"
  exit 0
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: docker is required to load the offline bundle" >&2
  exit 1
fi

echo "offline-bundle: loading images (no network access)"
docker load -i "$TMP_DIR/images.tar"
echo "offline-bundle: images loaded"
