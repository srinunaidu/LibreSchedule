#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build a self-contained offline install/upgrade bundle:
#   images.tar (docker save for API/web/postgres/caddy), manifest.json, SHA256SUMS
# Install/upgrade consumers use deploy/load-offline.sh (validate + docker load).
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: deploy/offline-bundle.sh [options]

Creates a .tar.gz offline bundle for use with:
  deploy/install.sh --offline <bundle.tar.gz>
  deploy/upgrade.sh --offline <bundle.tar.gz>

Options:
  --output <path>          Bundle path (default: dist/libreschedule-offline-<version>.tar.gz)
  --images-from-compose    Discover images with `docker compose config --images`
                           (always includes caddy:2-alpine, the web image base)
  --build                  Build/pull missing images before bundling
  --env-file <path>        Compose env file (default: <repo>/.env)
  --project <name>         Compose project name (default: libreschedule)
  --dry-run                Print the plan without saving images
  -h, --help               Show this help

Default images: ${API_IMAGE:-libreschedule-api:local},
${WEB_IMAGE:-libreschedule-web:local}, postgres:16-alpine, caddy:2-alpine.
Refuses if any image is missing locally unless --build is given.
USAGE
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CALLER_PWD="$(pwd)"
OUTPUT=""
IMAGES_FROM_COMPOSE=0
DO_BUILD=0
DRY_RUN=0
ENV_FILE="${ENV_FILE:-$ROOT_DIR/.env}"
PROJECT="${PROJECT:-libreschedule}"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT_DIR/deploy/docker-compose.yml}"
API_IMAGE="${API_IMAGE:-}"
WEB_IMAGE="${WEB_IMAGE:-}"
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:16-alpine}"
CADDY_IMAGE="${CADDY_IMAGE:-caddy:2-alpine}"

resolve_path() {
  local p="$1"
  if [[ "$p" == /* ]]; then printf '%s' "$p"; else printf '%s/%s' "$CALLER_PWD" "$p"; fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output) OUTPUT="${2:-}"; shift 2 ;;
    --images-from-compose) IMAGES_FROM_COMPOSE=1; shift ;;
    --build) DO_BUILD=1; shift ;;
    --env-file) ENV_FILE="${2:-}"; shift 2 ;;
    --project) PROJECT="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -n "$ENV_FILE" ]]; then ENV_FILE="$(resolve_path "$ENV_FILE")"; fi
if [[ -n "$OUTPUT" ]]; then OUTPUT="$(resolve_path "$OUTPUT")"; fi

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

if [[ -z "$API_IMAGE" ]]; then API_IMAGE="$(read_env_value API_IMAGE "$ENV_FILE")"; fi
if [[ -z "$WEB_IMAGE" ]]; then WEB_IMAGE="$(read_env_value WEB_IMAGE "$ENV_FILE")"; fi
API_IMAGE="${API_IMAGE:-libreschedule-api:local}"
WEB_IMAGE="${WEB_IMAGE:-libreschedule-web:local}"

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

log() { printf '[offline-bundle] %s\n' "$*"; }
die() { printf '[offline-bundle] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ "$DRY_RUN" -eq 0 ]] && ! command -v docker >/dev/null 2>&1; then
  die "docker is required"
fi

# ---- resolve image list ----
IMAGES_RAW=""
if [[ "$IMAGES_FROM_COMPOSE" -eq 1 ]]; then
  if ! command -v docker >/dev/null 2>&1; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
      log "dry-run: docker unavailable; using default image list"
      IMAGES_RAW="$(printf '%s\n%s\n%s\n%s\n' "$API_IMAGE" "$WEB_IMAGE" "$POSTGRES_IMAGE" "$CADDY_IMAGE")"
    else
      die "docker is required for --images-from-compose"
    fi
  else
    compose_env_args=(--env-file "$ENV_FILE")
    if [[ ! -f "$ENV_FILE" ]]; then
      die "--images-from-compose needs an env file: $ENV_FILE"
    fi
    if ! compose_images="$(docker compose -p "$PROJECT" "${compose_env_args[@]}" -f "$COMPOSE_FILE" config --images 2>/dev/null)"; then
      die "could not read images from compose config (check $ENV_FILE)"
    fi
    # Always include the Caddy base image used by frontend/Dockerfile.
    IMAGES_RAW="$(printf '%s\n%s\n' "$compose_images" "$CADDY_IMAGE")"
  fi
else
  IMAGES_RAW="$(printf '%s\n%s\n%s\n%s\n' "$API_IMAGE" "$WEB_IMAGE" "$POSTGRES_IMAGE" "$CADDY_IMAGE")"
fi

IMAGES=()
while IFS= read -r img; do
  [[ -n "$img" ]] || continue
  IMAGES+=("$img")
done < <(printf '%s\n' "$IMAGES_RAW" | sed '/^[[:space:]]*$/d' | sort -u)

if [[ "${#IMAGES[@]}" -eq 0 ]]; then
  die "no images resolved"
fi

GIT_SHA="$(git -C "$ROOT_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
if [[ -n "${APP_VERSION:-}" ]]; then
  VERSION="$APP_VERSION"
else
  VERSION="$(git -C "$ROOT_DIR" describe --tags --always 2>/dev/null || echo 0.1.0-dev)"
fi
VERSION_SAFE="$(printf '%s' "$VERSION" | tr -c 'A-Za-z0-9._-' '_')"
if [[ -z "$OUTPUT" ]]; then
  OUTPUT="$ROOT_DIR/dist/libreschedule-offline-${VERSION_SAFE}.tar.gz"
fi

log "version: $VERSION"
log "git sha: $GIT_SHA"
log "images:"
for img in "${IMAGES[@]}"; do log "  - $img"; done
log "output: $OUTPUT"

if [[ "$DRY_RUN" -eq 1 ]]; then
  if command -v docker >/dev/null 2>&1; then
    for img in "${IMAGES[@]}"; do
      if docker image inspect "$img" >/dev/null 2>&1; then
        log "found image: $img"
      else
        log "MISSING image: $img (would fail without --build)"
      fi
    done
  else
    log "dry-run: docker unavailable; skipping image presence checks"
  fi
  log "dry-run complete (no archive written)"
  exit 0
fi

compose() {
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

if [[ "$DO_BUILD" -eq 1 ]]; then
  log "building api and web images"
  if [[ -f "$ENV_FILE" ]]; then
    compose build api web || die "compose build failed"
  else
    die "--build requires an env file: $ENV_FILE"
  fi
  # Ensure third-party runtime images exist locally.
  for img in "$POSTGRES_IMAGE" "$CADDY_IMAGE"; do
    if ! docker image inspect "$img" >/dev/null 2>&1; then
      log "pulling $img"
      docker pull "$img" || die "docker pull failed for $img"
    fi
  done
fi

MISSING_COUNT=0
MISSING_LIST=""
for img in "${IMAGES[@]}"; do
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    MISSING_COUNT=$((MISSING_COUNT + 1))
    MISSING_LIST="${MISSING_LIST}  - ${img}
"
  fi
done
if [[ "$MISSING_COUNT" -gt 0 ]]; then
  printf '[offline-bundle] ERROR: missing local images:\n' >&2
  printf '%s' "$MISSING_LIST" >&2
  printf 'Build/pull them first, or re-run with --build.\n' >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  die "python3 is required to write manifest.json"
fi

umask 077
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/libreschedule-bundle.XXXXXX")"
cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT
STAGE="$WORK_DIR/stage"
mkdir -p "$STAGE"

log "saving ${#IMAGES[@]} images to images.tar"
docker save -o "$STAGE/images.tar" "${IMAGES[@]}"

# Collect image metadata as TSV: name<TAB>id<TAB>size<TAB>repo_digests(comma)
META_FILE="$WORK_DIR/images.tsv"
: > "$META_FILE"
for img in "${IMAGES[@]}"; do
  image_id="$(docker image inspect --format '{{.Id}}' "$img")"
  image_size="$(docker image inspect --format '{{.Size}}' "$img")"
  digests="$(docker image inspect --format '{{range .RepoDigests}}{{.}} {{end}}' "$img" | tr -s ' ' ',' | sed 's/,$//')"
  printf '%s\t%s\t%s\t%s\n' "$img" "$image_id" "$image_size" "$digests" >> "$META_FILE"
done

TAR_SHA="$(sha256_file "$STAGE/images.tar")"
TAR_SIZE="$(wc -c < "$STAGE/images.tar" | tr -d ' ')"
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

python3 - "$STAGE/manifest.json" "$META_FILE" "$GIT_SHA" "$VERSION" "$CREATED_AT" "$TAR_SHA" "$TAR_SIZE" <<'PY'
import json
import pathlib
import sys

manifest_path = pathlib.Path(sys.argv[1])
meta_path = pathlib.Path(sys.argv[2])
git_sha, version, created_at, tar_sha, tar_size = sys.argv[3:8]
images = []
for line in meta_path.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    name, image_id, size, digests = (line.split("\t") + ["", "", "", ""])[:4]
    repo_digests = [d for d in digests.split(",") if d]
    images.append(
        {
            "name": name,
            "id": image_id,
            "repo_digests": repo_digests,
            "digest": repo_digests[0] if repo_digests else image_id,
            "size_bytes": int(size or 0),
        }
    )
manifest = {
    "format": 1,
    "git_sha": git_sha,
    "version": version,
    "created_at": created_at,
    "image_tar_sha256": tar_sha,
    "images": images,
    "files": {
        "images.tar": {"sha256": tar_sha, "size_bytes": int(tar_size)},
    },
}
manifest_path.write_text(
    json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
PY

MANIFEST_SHA="$(sha256_file "$STAGE/manifest.json")"
printf '%s  images.tar\n%s  manifest.json\n' "$TAR_SHA" "$MANIFEST_SHA" > "$STAGE/SHA256SUMS"

OUTPUT_DIR="$(dirname "$OUTPUT")"
mkdir -p "$OUTPUT_DIR"
TMP_OUT="$WORK_DIR/bundle.tar.gz"
if tar --version 2>/dev/null | grep -q 'GNU tar'; then
  tar --sort=name --mtime='UTC 1970-01-01' --owner=0 --group=0 --numeric-owner \
    -czf "$TMP_OUT" -C "$STAGE" manifest.json SHA256SUMS images.tar
else
  (cd "$STAGE" && tar -czf "$TMP_OUT" manifest.json SHA256SUMS images.tar)
fi
mv -f "$TMP_OUT" "$OUTPUT"

BUNDLE_SHA="$(sha256_file "$OUTPUT")"
log "wrote $OUTPUT"
log "bundle sha256: $BUNDLE_SHA"
log "manifest sha256: $MANIFEST_SHA"
log "next: copy the bundle to the target host and run deploy/install.sh --offline <bundle>"
