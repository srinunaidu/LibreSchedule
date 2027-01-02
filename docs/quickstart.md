# Quickstart (local development)

For a production-style single-VM install, use [install.md](install.md). This
page is for evaluating or developing locally with Docker Compose and the
backend/frontend dev servers.

## Prerequisites

- Docker Engine + Compose v2 (for the full stack), or
- Python 3.12 (backend), Node.js 22 (frontend), PostgreSQL 16 (if running
  services outside Docker), `make`.

## Option A: full stack with Docker Compose

```bash
git clone https://github.com/srinunaidu/LibreSchedule.git
cd LibreSchedule

# Fastest: let the installer generate .env (0600) with random secrets
./deploy/install.sh --dry-run --base-url http://localhost:8080 --skip-prerender
./deploy/install.sh --base-url http://localhost:8080 --skip-prerender

# Or create .env manually and replace every <REPLACE: ...> placeholder
cp .env.example .env
# edit POSTGRES_PASSWORD and DATABASE_URL (password must match); chmod 600 .env
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
```

Create the first Admin once the stack is ready:

```bash
./deploy/init-admin.sh --email admin@example.com --name "Admin"
```

Open `http://localhost:8080`, sign in with the one-time password printed by
`init-admin.sh`, change it, and complete the setup wizard at `/setup`.
`--skip-prerender` skips Playwright Chromium prerendering for a faster web
build (fine for local/dev; public sites should keep prerendering enabled).

Health checks:

```bash
curl -fsS http://localhost:8080/healthz
curl -fsS http://localhost:8080/readyz
```

Useful Compose commands (see the `Makefile` for shortcuts):

```bash
docker compose --env-file .env -f deploy/docker-compose.yml ps
docker compose --env-file .env -f deploy/docker-compose.yml logs -f --tail=100 api web worker
docker compose --env-file .env -f deploy/docker-compose.yml down          # stop
docker compose --env-file .env -f deploy/docker-compose.yml down -v       # stop + delete data
```

## Option B: run backend and frontend locally

Start PostgreSQL (for example `docker compose --env-file .env -f deploy/docker-compose.yml up -d postgres`),
then:

```bash
# Backend
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
export DATABASE_URL='postgresql+psycopg://libreschedule:<password>@localhost:5432/libreschedule'
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn libreschedule.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
# Frontend (new terminal)
cd frontend
npm ci
npm run dev
```

The Vite dev server proxies API calls; use `PUBLIC_BASE_URL`/`BASE_URL` in
`.env` as needed. Seed synthetic demo data (sites, teams, employees, demand):

```bash
cd backend
.venv/bin/python -m libreschedule.sample_data --dry-run
.venv/bin/python -m libreschedule.sample_data --preset office-mon-fri --employees 12 --weeks 4
```

See [sample-data.md](sample-data.md) for the validation workforce loader.

## Tests and checks

```bash
# Backend lint/type/tests (integration tests need DATABASE_URL; pytest applies migrations)
cd backend
.venv/bin/python -m ruff check . ../scripts
.venv/bin/python -m mypy libreschedule tests migrations
.venv/bin/python -m pytest

# Frontend
cd frontend
npm run lint
npx tsc --noEmit
npm test -- --run
npm run build

# Repo-wide
make api-check          # committed OpenAPI spec matches the FastAPI app
bash scripts/check_docs.sh
bash deploy/test-install.sh          # SKIP_LIVE=1 to skip the optional compose smoke
```

`deploy/test-install.sh` runs fast local checks (bash syntax, `--help`, error
paths, YAML validation, dry-run plans, synthetic offline bundle verification).
The live compose smoke is opt-in with `RUN_LIVE_INSTALL=1`; it also requires a
reachable Docker daemon and skips when Docker is unavailable or `SKIP_LIVE=1`.

## First-run flow

1. Bootstrap the Admin (`deploy/init-admin.sh` or `python -m libreschedule.bootstrap_admin`).
2. Sign in → forced password change.
3. Complete `/setup`: organisation info, site, teams/roles/skills, shifts and
   patterns, preset (`office-mon-fri`, `24x7-shift-ops`, `retail-7day`), review.
   The wizard can be skipped and resumed later; config stays editable in the UI.
4. Import workforce and demand data, create users/ESS accounts, run a forecast,
   generate and publish a schedule.

## Next steps

- [Install](install.md) for the production-style install, TLS, offline bundles.
- [Admin guide](admin-guide.md) for module-by-module operations.
- [User guide](user-guide.md) for employee self-service.
- [API guide](api.md) for the OpenAPI contract and authentication.
