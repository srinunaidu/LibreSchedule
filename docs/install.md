# Install

LibreSchedule installs on a single Linux VM or mini-PC with Docker Engine and
the Compose v2 plugin. A clean install takes well under an hour (typically
10–25 minutes on a warm machine with a working internet connection). The same
installer supports fully offline hosts using an image bundle.

If you only want to evaluate locally on macOS/Linux, see [Quickstart](quickstart.md).

## Prerequisites

- Linux x86_64 or arm64 host (macOS works for the local dev stack, not as the
  production target).
- Docker Engine 24+ with the Compose v2 plugin (`docker compose version`).
- `curl`.
- `git` (for the online install from a checkout).
- Optional: `openssl` (used to generate random secrets; a fallback generator is
  used when absent), `crontab` (only for `--with-backup-cron`).
- 20 GB+ free disk (see sizing profiles below); ports `8080` (or your chosen
  `--port`) and, with `--tls internal`, `443` and the HTTP redirect port free.
- Outbound internet only for the online mode (image pulls/builds). Offline mode
  needs none.

## Sizing profiles

Choose `--profile small|standard|large` (written into `.env` as
`LIBRESCHEDULE_PROFILE`, `SOLVER_PARALLELISM`, and worker settings):

| Profile | Associates | Suggested starting resources |
|---|---|---|
| `small` (default) | up to ~1,000 | 2–4 vCPU / 4–8 GB RAM / 80 GB SSD, `SOLVER_PARALLELISM=2` |
| `standard` | ~1,000–3,000 | 4–8 vCPU / 16 GB RAM / 120 GB SSD, `SOLVER_PARALLELISM=4` |
| `large` | up to 10,000 | 8–16 vCPU / 32 GB RAM / 200 GB SSD, `SOLVER_PARALLELISM=6` |

These are starting points; scale vertically first. `standard` is a middle
profile for growing teams; `large` targets the validated 10k-associate shape
from the planning docs.

## Online install (recommended for connected hosts)

```bash
git clone https://github.com/srinunaidu/LibreSchedule.git /opt/libreschedule
cd /opt/libreschedule
git checkout <release-tag>          # e.g. v1.0.0
./deploy/install.sh --base-url http://192.168.1.20:8080 --profile small
./deploy/init-admin.sh --email admin@example.com --name "Site Admin"
```

What `install.sh` does:

1. Preflights `docker`, `docker compose`, and `curl` (optional `openssl`).
2. Refuses to overwrite an existing `.env`; with `--force` it first copies the
   old file to `.env.bak.<UTC-timestamp>` with mode `0600`.
3. Generates `.env` with mode `0600` containing random `POSTGRES_PASSWORD`,
   `SESSION_SECRET`, `ENCRYPTION_KEY`, derived `DATABASE_URL`, `BASE_URL`,
   `PUBLIC_BASE_URL`, `APP_VERSION`, `WEB_PORT`, `TLS_MODE`/`TLS_PORT`, and the
   sizing profile values. Generated secrets are never printed.
4. Online mode runs `docker compose ... up -d --build` (which starts Postgres,
   runs the one-shot `migrate` service, then starts `api`, `worker`, and `web`).
5. Waits for `/healthz` and `/readyz` through the web gateway (default timeout
   180 s; `--health-timeout <sec>` overrides).
6. Optionally installs a daily 02:00 host cron line with `--with-backup-cron`.
7. Prints next steps (create the first admin, open the URL, finish the setup
   wizard).

The first admin is **not** created automatically. Run `deploy/init-admin.sh`:

- It executes `docker compose ... exec -T api python -m libreschedule.bootstrap_admin`.
- The account is active, role `admin`, `must_change_password=true`, and writes
  a `user.create` audit event with actor role `cli`.
- Without `--password-file`, a strong one-time password is generated and printed
  to stdout **once**. The user must change it at first login.
- `--password-file <path>`: if the file exists, its contents are used as the
  password; if it does not exist, the generated password is written there with
  mode `0600` instead of being printed.
- It refuses if an Admin already exists unless `--allow-second-admin` is passed.
- Passwords and hashes are never written to logs or files by the service.

If `init-admin.sh` fails because the API is not ready yet, wait for
`/readyz` and rerun it.

## Offline install (air-gapped / no internet)

Build a bundle on a connected machine with the same CPU architecture and
matching source revision:

```bash
# On the connected machine, from the repo checkout
./deploy/offline-bundle.sh --build --output libreschedule-offline.tar.gz
# Optionally restrict to the images resolved from compose (plus caddy base):
# ./deploy/offline-bundle.sh --images-from-compose --build --output libreschedule-offline.tar.gz
sha256sum libreschedule-offline.tar.gz   # shasum -a 256 on macOS
```

`offline-bundle.sh` needs `docker` and `python3` on the connected build machine;
the target offline host needs only Docker + the bundle.

The bundle is a `.tar.gz` containing:

| File | Purpose |
|---|---|
| `images.tar` | `docker save` archive for the API image, web image, `postgres:16-alpine`, and `caddy:2-alpine` |
| `manifest.json` | `git_sha`, `version`, `created_at`, image names/ids/digests, `image_tar_sha256`, file sizes/checksums |
| `SHA256SUMS` | SHA-256 checksums for `images.tar` and `manifest.json` |

Copy the bundle and source checkout (for example a `git archive` or the same
release tag from a tarball) to the offline host, then:

```bash
cd /opt/libreschedule
sha256sum -c libreschedule-offline.tar.gz.sha256   # verify copied bundle checksum
./deploy/install.sh --offline ./libreschedule-offline.tar.gz \
  --base-url http://192.168.1.20:8080 --profile small
```

In offline mode `install.sh` verifies the bundle manifest and `SHA256SUMS`,
loads the images with `docker load`, checks that every image required by compose
is present, and starts the stack with `docker compose ... up -d --no-build`.
It performs no image pull or build. The image tags in the bundle must match
`API_IMAGE`/`WEB_IMAGE` in `.env` (defaults: `libreschedule-api:local`,
`libreschedule-web:local`).

`deploy/load-offline.sh [--verify-only] [--dry-run] <bundle.tar.gz>` can also be
used standalone (for example before an offline upgrade).

The offline host still needs the repository checkout (compose files, scripts,
Caddy configs). No Python, Node, or network access is required there.

## Installer options

| Flag | Meaning |
|---|---|
| `--domain <host>` | Hostname for `BASE_URL`/`PUBLIC_BASE_URL`; scheme defaults to `http`, or `https` with `--tls internal` |
| `--base-url <url>` | Full base URL (mutually exclusive with `--domain`), e.g. `http://192.168.1.20:8080` |
| `--port <port>` | Host HTTP port (default `8080`) |
| `--tls off\|internal` | `off` (default) or `internal` (Caddy local CA TLS on `443`, HTTP redirect on `--port`) |
| `--tls-port <port>` | Host HTTPS port for `--tls internal` (default `443`; e.g. `8443`) |
| `--profile small\|standard\|large` | Sizing profile (default `small`) |
| `--offline <bundle.tar.gz>` | Install from an offline image bundle (no pull/build) |
| `--skip-prerender` | Set `SKIP_PRERENDER=1` for a fast emergency web build (crawlers get the SPA shell; not for public launch) |
| `--with-backup-cron` | Add a daily 02:00 cron line that runs `backup.sh` in the `api` container |
| `--force` | Back up an existing `.env` (mode `0600`) and regenerate it |
| `--env-file <path>` | Env file path (default `<repo>/.env`) |
| `--project <name>` | Compose project name (default `libreschedule`) |
| `--health-timeout <sec>` | Health wait timeout (default `180`) |
| `--dry-run` | Validate, verify offline bundle, and print the plan without writing or starting anything |
| `-h`, `--help` | Show help |

Compose is always invoked as:

```bash
docker compose -p <project> --env-file <env> -f deploy/docker-compose.yml
# plus, when --tls internal / TLS_MODE=internal:
#   -f deploy/docker-compose.tls.yml
```

## LAN-first defaults and TLS

The default install is LAN-first: HTTP on port `8080`, no public DNS or
certificate required. `BASE_URL` is `http://localhost:<port>` unless you pass
`--base-url` or `--domain`. For other machines on the LAN to reach it, pass the
host's LAN IP or DNS name, e.g. `--base-url http://192.168.1.20:8080` or
`--domain libreschedule.lan`. For a self-hosted app on a trusted LAN, HTTP is
usable; use TLS when credentials traverse untrusted networks.

### Option A: internal TLS (Caddy local CA)

```bash
./deploy/install.sh --domain libreschedule.lan --tls internal --profile small
```

This writes `TLS_MODE=internal`, `TLS_PORT=443`, `TLS_HOST=libreschedule.lan`,
and `BASE_URL=https://libreschedule.lan`, and adds
`-f deploy/docker-compose.tls.yml`, which mounts
[`deploy/Caddyfile.lan-tls`](../deploy/Caddyfile.lan-tls) and publishes port
`443` in addition to the existing HTTP port (which redirects to HTTPS). Caddy
issues a locally signed certificate for `TLS_HOST` (the host from `BASE_URL`)
using `tls internal` (its local root CA). Use a DNS hostname that resolves to
the server (add it to LAN DNS or client hosts files) and avoid changing
`TLS_HOST` by hand. The certificate is not publicly trusted, so browsers show a
warning until the local root CA is trusted on client devices:

```bash
# Fetch Caddy's local root CA from the running web container
docker compose -p libreschedule --env-file .env \
  -f deploy/docker-compose.yml -f deploy/docker-compose.tls.yml \
  exec web cat /data/caddy/pki/authorities/local/root.crt > libreschedule-root.crt
```

Import `libreschedule-root.crt` into the OS/browser trust store on admin and
employee devices. Use `--tls-port 8443` if port 443 is unavailable (for example
`--domain libreschedule.lan --tls internal --tls-port 8443`, which sets
`BASE_URL=https://libreschedule.lan:8443`). With TLS, session cookies carry
`Secure` when `BASE_URL` is `https://`.

### Option B: external TLS proxy / ACME (public domain)

Keep the default HTTP-only stack behind a reverse proxy that terminates TLS
(Caddy with Let's Encrypt, nginx, Cloudflare Tunnel, a corporate load balancer):

```bash
./deploy/install.sh --base-url https://schedule.example.com --tls off
```

Point the proxy at `http://127.0.0.1:8080` and forward the `Host` header. The
default [`deploy/Caddyfile`](../deploy/Caddyfile) serves the SPA and proxies
`/api/*`, `/healthz`, and `/readyz`. Set `BASE_URL`/`PUBLIC_BASE_URL` to the
public `https://` URL so links, redirects, and CSRF origin checks match. The
optional host updater and reference-VPS proxy example are in
[ops-portal-update.md](ops-portal-update.md) and
[marketing/07-deploy-verification.md](marketing/07-deploy-verification.md).

## Headless configuration

After sign-in (and the forced password change), an Admin can complete the
first-run wizard at `/setup` or apply a declarative config file headlessly:

```bash
# On a host with the backend Python environment installed
./deploy/config-apply.sh --file org-config.json --dry-run
./deploy/config-apply.sh --file org-config.json

# Or inside the api container (mount/copy the config file into /app/data first)
docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml \
  exec -T api python -m libreschedule.setup apply --file /app/data/org-config.json
```

Config apply is idempotent, audited (`config.apply`), and supports the three
built-in presets: `office-mon-fri`, `24x7-shift-ops`, and `retail-7day`.

## Verify and operate

```bash
curl -fsS http://localhost:8080/healthz      # {"status":"ok"}
curl -fsS http://localhost:8080/readyz       # {"status":"ready"} (DB reachable, schema at head)
curl -kfsS https://localhost/healthz         # --tls internal
docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml ps
docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml logs --tail=100 api web worker
```

Next steps after install:

1. Create the first Admin with `deploy/init-admin.sh`.
2. Open the URL, sign in, change the one-time password, and complete `/setup`
   (or apply a config/preset).
3. Import employees/org data in **Admin > Imports** and invite users.
4. Confirm backups: run `backup.sh` once and set a schedule
   (`--with-backup-cron` or your own cron); see [backup-restore.md](backup-restore.md).
5. Read [admin-guide.md](admin-guide.md), [runbook.md](runbook.md), and
   [upgrade.md](upgrade.md) before go-live.

## External calls and privacy

LibreSchedule has no telemetry and sends no usage data. By default the only
outbound call is the version-only update check against GitHub Releases (disable
with `UPDATE_CHECK_ENABLED=false` in `.env` or the Admin setting). Optional
features are opt-in: SMTP email, public portal analytics (build-time env),
and the portal-triggered host updater. Offline installs can disable the update
check too.

## Uninstall / reset

`docker compose -p libreschedule --env-file .env -f deploy/docker-compose.yml down`
stops the stack; add `-v` to delete the `pgdata`, `app_data`, and `backups`
volumes (this deletes all data; take a backup first). Remove `.env` and the
repository directory to clean up the host.
