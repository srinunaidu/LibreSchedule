# Feature: foundation

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30.** Designer draft provenance: the body of this contract was written by the designer for review and is retained as drafted, except where the sign-off amendments or owner decisions state otherwise.
Legend: **[L]** = locked by human decision; **[P]** = proposed, needs approval; **[A]** = assumption made by designer (not a locked decision, confirm or override).

## Owner sign-off amendments (2026-12-30)

- Repository is `https://github.com/srinunaidu/LibreSchedule` (owner `srinunaidu`, default branch `main`).
- `holidays` entity + holiday import type added to the model (per-site holidays; slice B07).
- Attendance import is post-MVP; MVP `scheduled vs actual` uses approved time-off only (`attendance_records` retained in schema for later, importer deferred).
- Schedule change requests (ESS edits touching published shifts → Analyst review) to be contracted in B16/B23.
- The 28-slice build plan in `docs/plan/03-build-plan.md` supersedes the slice list in section 11 as the build record.
- Setup wizard + declarative config + presets (B10), approvals inbox (B23), dashboards (B25) added.

## 1. Scope summary, assumptions, open decisions

**Scope.** Foundation delivers the installable, secure, multi-user skeleton of LibreSchedule and the persistent data model every later module builds on: single-company deployment (Docker Compose on one VM, prebuilt images), authentication with the three roles (Admin, Analyst, ESS) on an extensible permission model, org configuration (sites, teams, job roles, skills, shift blocks, shift templates, fixed shift patterns), workforce registry (employees, skills, pattern assignments, effective-dated), availability, time-off requests, demand history, forecast storage, schedule storage and lifecycle (no solver in this contract), swap-request storage/state machine, Postgres-backed job queue, generic import engine with dry-run/commit, audit log, settings, backup/restore scripts, update check, and a committed OpenAPI contract. Solver logic, forecast math, reports, insights, and full ESS UX are delivered by the build slices in section 11.

**Locked constraints honored:** Apache-2.0; single-VM Docker Compose under 1 hour; one install = one company; FastAPI + React/TS + PostgreSQL + OR-Tools CP-SAT + Python stats libs; no Redis; 1,000–10,000 associates, multi-site, every associate has an ESS account; roles Admin/Analyst/ESS only, permission model extensible; no payroll/rates/tax; no hourly flexible-shift optimization; no HRIS connectors beyond files; no mobile app; no custom report builder; no Manager role.

**Assumptions [A] (not locked; challenge any):**
- A1. Images are published as public prebuilt OCI images on GHCR for the repo `srinunaidu/LibreSchedule`; release tags drive update-check.
- A2. Every associate has a unique work email or login identifier; login is email + password. (See Q2.)
- A3. Every associate belongs to exactly one team at a time and one site via the team; site has one IANA timezone.
- A4. Standard Python tooling (uv/pip), Node 20 for build only, no Node at runtime (web is static files behind Caddy).
- A5. No email delivery in v1: notifications are in-app only; invites/resets are one-time links shown to the Admin or surfaced in-app (see Q2).
- A6. Reference hardware for performance budgets: 4–8 vCPU x86_64 or arm64, 16 GB RAM, SSD.
- A7. Demand history granularity is one row per day per series; forecast horizon default 4 weeks (see Q6).
- A8. "Hours" means contracted/scheduled/worked/overtime hours only; no monetary concept exists anywhere in schema or API.

**Decisions needing human approval (sharp questions; max 8):**
1. **Swap approval (Q1):** When the target associate accepts a swap and hard constraints pass, is the swap auto-approved, or must an Analyst/Admin explicitly approve it? (Contract stores `pending_approval` either way.)
2. **ESS identity (Q2):** Does every associate have a work email we can use for login/reset, or must ESS login use employee number + a one-time code printed/distributed by the Admin? There is no email sending in v1 — is in-app/Admin-mediated invite and reset acceptable?
3. **Overtime definition (Q3):** What is overtime for salaried fixed-shift staff: weekly hours above contracted hours only, or also daily >8h and/or 7th consecutive day? Fixed rule or per-install setting with a stated default?
4. **Scheduled vs actual (Q4):** Is actual attendance sourced only from approved time-off (assume on-duty otherwise), or does MVP require a time-clock/absence CSV import (`attendance_records`)? Who records absences?
5. **Fairness meaning (Q5):** Which distributions must the solver equalize and in what priority order — weekends, evening/night blocks, total hours, overtime? Are associates shown their own fairness position?
6. **Horizon and change control (Q6):** Default planning horizon (2 or 4 weeks) and publish lead time? When an ESS availability change or time-off request touches already-published shifts, is it auto-blocked or routed to Analyst review as a schedule-change request?
7. **Update check (Q7):** Is the GitHub release check (version-only outbound HTTPS call) on by default with an Admin opt-out, or off by default?
8. **Backup target (Q8):** Is local-disk-only backup acceptable for v1 (backups volume, 7-day retention), or must installs support an Admin-provided mount path (NAS), and what RPO/retention is required?

---

## 2. Architecture decisions

| ID | Decision | Rationale | Status |
|----|----------|-----------|--------|
| AD-1 | License Apache-2.0 with SPDX headers; contributions require DCO sign-off and public spec-change proposals. | Permissive OSS; DCO avoids CLA friction. | License **[L]**; DCO **[P]** |
| AD-2 | Single-VM Docker Compose, one install = one company, no tenant column anywhere; five services (`postgres`, `api`, `worker`, `web`, one-shot `migrate`) + Caddy inside `web`. | Locked deployment; simplest ops for SMB self-hosting. Service split **[P]**. | **[L]** shape; **[P]** services |
| AD-3 | Pinned toolchain: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (sync, psycopg3), Alembic, PostgreSQL 16, React 18 + TypeScript + Vite, OR-Tools CP-SAT (pin exact version), numpy for forecasting. | Locked stack; sync SQLAlchemy avoids async complexity in worker/CP-SAT code; pinning CP-SAT preserves determinism claims. | **[L]** stack; **[P]** versions/libs |
| AD-4 | No Redis. Job queue is the `jobs` table: workers claim with `SELECT … FOR UPDATE SKIP LOCKED`, `LISTEN/NOTIFY` for wakeups with 2s poll fallback. | Locked no-Redis; one datastore to back up; 10k scale is far below queue limits. | **[L]** no Redis; **[P]** queue design |
| AD-5 | Single monorepo: `backend/`, `frontend/`, `api-spec/`, `deploy/`, `spec/`, `docs/`. | One builder loop, atomic API+client changes. | **[P]** |
| AD-6 | Auth = opaque 256-bit session tokens stored SHA-256-hashed in `sessions`, delivered only as `HttpOnly; Secure; SameSite=Lax` cookie. No JWT. Argon2id password hashing. CSRF double-submit (`X-CSRF-Token`) required on all non-GET requests. Idle 12h / absolute 7d TTL. | Logout and disabling users take effect immediately; no token-revocation gap; cookie auth needs no client secret. | **[P]** |
| AD-7 | Authorization is a code-defined permission map `(resource, action) → set of role codes`; `roles` table seeds `admin`, `analyst`, `ess` (FK from `users`). Adding a role later = seed row + map entry, no schema change. | Requirement: no Manager role now, add roles later. | Roles **[L]**; mechanism **[P]** |
| AD-8 | Keys are `bigint generated always as identity`; all timestamps `timestamptz` in UTC; calendar facts are `date` in the site's timezone; shift times are local wall-clock `time` on `shift_templates` (start, duration, crosses-midnight flag), never UTC. | Small indexes at multi-million-row demand grain; DST-safe wall-clock shifts. Enumeration risk mitigated by authorization checks. | **[P]** |
| AD-9 | API is `/api/v1`, OpenAPI 3.1 committed at `api-spec/openapi.yaml`; CI regenerates from FastAPI and fails on drift; TS client generated into `frontend/src/api/generated`. Errors are RFC 7807 `application/problem+json` with stable `code`. | Locked "OpenAPI-first"; builders and UI share one contract. | **[P]** |
| AD-10 | Workforce/org entities use `archived_at` soft delete; hard delete only by Admin and only when unreferenced; schedules drafts can be deleted, published schedules never. | Auditability and historical reporting. | **[P]** |
| AD-11 | Uploaded files stored on local volume `uploads` as `<sha256>.<ext>` under `LIBRESCHEDULE_DATA_DIR`, never publicly served; downloads via authenticated API; raw uploads retained 30 days after batch completion, then purged by a job. | No object store in v1; avoids uncontrolled PII retention. | **[P]** |
| AD-12 | Import pipeline runs inside the worker: parse → map → stage rows in `import_rows` → validate → dry-run preview → explicit commit in one DB transaction (chunked only above 25k rows with checkpoints). Atomic by default, partial commit opt-in. | Predictable, idempotent, no half-imported org data. | **[P]** |
| AD-13 | Demand grain is `(team_id, job_role_id, shift_block_id, date)` daily. `shift_blocks` are per-site named windows (e.g. AM/PM/Night) referenced by templates. | Matches "team/role/shift-block"; avoids storing clock times in demand. | **[P]** |
| AD-14 | Forecasting is a per-series statistical baseline computed in the worker with numpy: day-of-week factors from robust median of last 8 same-weekdays, damped linear trend on weekly means, non-negative integer output, 80% prediction interval from residual quantiles, moving-average fallback for sparse series; backtest on last 28 days stored as MAE/WMAPE/bias. Overrides applied post-forecast and never overwritten by recompute. | No external service; explainable; fast at 10k. Heavier models can plug in behind the same tables later. | **[P]** |
| AD-15 | CP-SAT solves one sub-model per (team, ISO week) with a single worker thread (`num_search_workers=1`), fixed `random_seed` derived from `(solver_version, site, team, week_start)`; sub-models run in parallel processes/threads inside the worker. Hard constraints: availability, approved time-off, required skill, one shift/day, max hours/week, max consecutive days, fixed pattern. Soft (lexicographic weights): uncover shortfall (highest) > hours deviation from contracted (if Q3) > fairness > stability vs previous week. Shortfall becomes open shifts, never infeasibility. | Deterministic because sub-models are independent and single-threaded; parallel across teams; accommodates up to 10k. | **[P]** |
| AD-16 | Schedules are per site and ISO week with `version`; lifecycle draft → published → archived. Exactly one row per (site, week_start) may be draft or published. Publishing freezes assignments; edits to a published week create a new draft version with `supersedes_id`; publishing it archives the old one. ESS only ever sees published rows. | Immutable history, auditable changes, safe ESS visibility. | **[P]** |
| AD-17 | `audit_log` is append-only: no update/delete API; DB trigger rejects UPDATE/DELETE; writes happen in the same transaction as the audited change. | Defensible change history. | **[P]** |
| AD-18 | No payroll concept: schema guard test scans migrations and models for any column matching `pay|salary|wage|rate|tax|bonus`, and no API accepts monetary fields. Overtime is hours only. | Locked scope, made testable. | Scope **[L]**; guard **[P]** |
| AD-19 | Alembic migrations, forward-only, run by one-shot `migrate` service before `api`/`worker` start; `api` readiness returns 503 if schema is behind head; upgrade script takes a backup before migrating. | No downgrade support in v1; safe upgrades. | **[P]** |
| AD-20 | Update check calls GitHub Releases `latest` (5s timeout, daily, cached in `settings`), Admin-visible only, opt-out (see Q7); it never downloads or executes anything. Upgrades are script-driven first (`deploy/upgrade.sh` with pinned image digests); in-UI one-click only later, gated on Admin auth + CSRF + typed confirmation + same-origin. | Supply-chain safety on self-hosted VMs. | **[P]** |
| AD-21 | Health: `/healthz` liveness (no auth, no DB), `/readyz` (DB + migration head), worker heartbeat row. Logs are structured JSON to stdout; no telemetry/analytics; no outbound calls except the update check. | Operable without external services. | **[P]** |
| AD-22 | Install generates `.env` (mode 0600) with random `POSTGRES_PASSWORD`, `SESSION_SECRET`, `ENCRYPTION_KEY`; creates an initial Admin via `deploy/init-admin.sh` that prints a one-time password and forces change at first login. | No default credentials. | **[P]** |
| AD-23 | Rate limiting: in-process token buckets in `api` (login by IP and by account, 10/min and 5/min) plus DB-backed failure counters and lockout for credential stuffing; single `api` replica is documented as the deployment shape. | No Redis; single replica makes in-process limits sufficient. | **[P]** |
| AD-24 | OIDC is not implemented; `users.external_subject` and `settings.auth_oidc` key are reserved nullable so adding OIDC later needs no breaking migration. | Locked "optional OIDC later". | **[P]** |
| AD-25 | Notifications are in-app rows polled by the web client (30s); no email/push in v1. | No SMTP dependency or deliverability burden on self-hosters. | **[P]** |

---

## 3. Repo layout, compose services, queue, storage

**Repo layout**
```
/LICENSE  README.md  .env.example  .github/workflows/ci.yml
/api-spec/openapi.yaml                 # committed contract (generated + diffed in CI)
/backend/
  pyproject.toml  alembic.ini  alembic/versions/
  libreschedule/
    main.py  config.py  db.py  errors.py
    api/v1/          # routers per resource; deps_auth.py, deps_rbac.py
    core/            # auth, sessions, csrf, rate_limit, timeutil, pagination, audit
    models/          # SQLAlchemy models
    services/        # domain rules (lifecycles, availability overlap, import validation)
    importers/       # per-type adapters + templates
    jobs/            # job registry, runner, handlers: import_*, forecast_run, schedule_generate, backup, notify
    tests/{unit,integration,perf,fixtures}/
/frontend/
  package.json vite.config.ts  src/{app,api/generated,features,components}
/deploy/
  docker-compose.yml  .env.example  caddy/Caddyfile  Dockerfile.api  Dockerfile.web
  install.sh  upgrade.sh  init-admin.sh  backup.sh  restore.sh  upgrade-notify.sh
  cron/ (host cron examples)  test-install.sh
/docs/  install.md upgrade.md backup-restore.md rbac.md api-quickstart.md
/spec/features/<id>/contract.md
```

**Compose services (single host, user-defined bridge network; only `web` publishes ports 80/443):**

| Service | Image | Purpose | CPU/RAM (10k) | Volumes | Healthcheck |
|---|---|---|---|---|---|
| `postgres` | `postgres:16` | DB | 4 vCPU / 16 GB | `pgdata:/var/lib/postgresql/data` | `pg_isready` 10s |
| `migrate` | api image, one-shot | `alembic upgrade head` under advisory lock | 1 / 512 MB | — | exit 0 |
| `api` | api image | uvicorn (2 workers), sync endpoints, serves `/api/v1`, `/healthz`, `/readyz` | 2 / 2 GB | `uploads`, `backups` (status only) | `/readyz` |
| `worker` | api image | job runner + solver, `SOLVER_PARALLELISM=6` | 8 / 16 GB | `uploads`, `backups` | heartbeat row < 60s old |
| `web` | web image (Caddy + built SPA) | TLS termination (self-signed or provided cert), static SPA, reverse proxy `/api` | 1 / 512 MB | `caddy_data` | HTTP 200 on `/` |

Sizing guidance: 10k associates = table above (~16 vCPU / 35 GB / 200 GB SSD, `shared_buffers=4GB`, `max_connections=100`, pool 10 per service). ≤1k associates: 4 vCPU / 8 GB / 50 GB, `SOLVER_PARALLELISM=2`. Minimum supported: 2 vCPU / 4 GB / 20 GB (1k, single-week solves). `uploads` and `backups` are bind-mountable to host paths.

**Background job queue (Postgres only):**
- `jobs`: `kind`, `payload jsonb`, `scope_key` (e.g. `import:12`, `forecast:site:3`, `schedule:7`), `idempotency_key` (unique when not null; enqueue is `ON CONFLICT DO NOTHING`), `priority`, `status` (`queued|running|succeeded|failed|cancelled`), `attempts`, `max_attempts` (default 3), `run_after`, `locked_by`, `locked_at`, `heartbeat_at`, `progress_pct`, `progress_message`, `result jsonb`, `error text`, `cancel_requested bool`, timestamps.
- Partial unique index on `(kind, scope_key)` where `status in ('queued','running')` prevents duplicate active work for the same scope.
- Claim: `FOR UPDATE SKIP LOCKED` ordered by priority, `run_after`; wakeup via `NOTIFY jobs_ready` on enqueue plus 2s poll fallback.
- Retries: exponential backoff `min(300s, 5s * 2^attempt)` with ±20% jitter; job handler must be idempotent per `scope_key`; attempt counter visible in API.
- Heartbeat every 15s; a `queued/running` job with `heartbeat_at` older than 120s is reclaimed (attempts+1); `attempts > max_attempts` → `failed`.
- Cooperative cancel: worker checks `cancel_requested` at row batches and every solver check interval (≤5s); job ends `cancelled` within 15s.
- Progress written every ≤2s as `progress_pct` + message; API exposes `GET /jobs/{id}`.

**File storage:** local volume `uploads`; paths `<LIBRESCHEDULE_DATA_DIR>/uploads/<sha256-prefix>/<sha256>.<ext>`; max upload 50 MB (413 above); CSV parsed streaming UTF-8 (BOM tolerated), XLSX via openpyxl read-only; 30-day raw retention then purge job; downloads use a short-lived authenticated endpoint (`/imports/{id}/file`).

---

## 4. Data model

Enums (Postgres `CREATE TYPE` or checked text; all referenced as listed): `employee_status = active|leave|inactive|terminated`, `schedule_status = draft|published|archived`, `time_off_status = submitted|approved|declined|cancelled`, `partial_day = full|am|pm`, `swap_kind = swap|giveaway`, `swap_status = open|accepted|pending_approval|approved|declined|withdrawn|expired`, `job_status = queued|running|succeeded|failed|cancelled`, `import_status = uploaded|parsed|validated|dry_run_ready|committing|committed|failed|cancelled`, `import_type = sites|teams|job_roles|skills|shift_blocks|shift_templates|shift_patterns|pattern_slots|employees|employee_skills|pattern_assignments|availability|time_off|demand_history|attendance|users`, `forecast_method = dow_trend|dow_median|override`, `attendance_status = worked|absent|no_show|partial`, `rule_kind = available|unavailable`, `token_kind = invite|reset`.

**Identity & audit**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| roles | code pk, name, description | seeded `admin`,`analyst`,`ess`; read-only via API |
| users | id pk, email citext, display_name, password_hash, role_code fk→roles, employee_id fk→employees null, active bool, must_change_password bool, external_subject text null, last_login_at, created_at, updated_at | unique(lower(email)); unique(employee_id) where not null; index(role_code) |
| sessions | id pk, user_id fk, token_hash bytea, csrf_token_hash, created_at, last_seen_at, expires_at, revoked_at, ip inet, user_agent | unique(token_hash); index(user_id, expires_at) |
| user_tokens | id pk, user_id fk, kind token_kind, token_hash bytea, expires_at, used_at | unique(token_hash); index(user_id) |
| audit_log | id pk, at, actor_user_id fk null, actor_role, action text, resource_type, resource_id bigint null, before jsonb null, after jsonb null, ip inet, user_agent, request_id | index(at desc), index(resource_type, resource_id), index(actor_user_id, at); trigger blocks UPDATE/DELETE |

**Org configuration**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| sites | id pk, code, name, timezone (IANA), address, active bool, archived_at | unique(code); timezone validated against tz database |
| teams | id pk, site_id fk→sites, code, name, archived_at | unique(site_id, code); index(site_id) |
| job_roles | id pk, code, name, archived_at | unique(code) |
| skills | id pk, code, name, archived_at | unique(code) |
| shift_blocks | id pk, site_id fk, code, name, window_start time, window_end time, sort_order int | unique(site_id, code) |
| shift_templates | id pk, site_id fk, shift_block_id fk, code, name, start_time time, end_time time, duration_minutes int, break_minutes int, crosses_midnight bool, required_skill_id fk→skills null, archived_at | unique(site_id, code); check(duration_minutes > 0, duration_minutes ≤ 24*60, break_minutes ≥ 0, break_minutes < duration_minutes); index(shift_block_id) |
| shift_patterns | id pk, site_id fk, team_id fk null, code, name, cycle_weeks int (1..8), anchor_date date, archived_at | unique(site_id, code); check(cycle_weeks between 1 and 8) |
| shift_pattern_slots | pattern_id fk, week_index int (0-based), weekday int (1=Mon..7=Sun), shift_template_id fk null | pk(pattern_id, week_index, weekday); template site must equal pattern site (service check); null template = off |
| employees | id pk, employee_number, first_name, last_name, email citext null, site_id fk, team_id fk null, job_role_id fk, employment_status employee_status, contracted_hours_per_week numeric(5,2), max_hours_per_week numeric(5,2), seniority_date date null, archived_at, created_at, updated_at | unique(employee_number); unique(lower(email)) where not null; check(0 < contracted_hours_per_week ≤ max_hours_per_week ≤ 168); index(team_id), index(site_id), index(job_role_id); team.site_id must equal employee.site_id (service check) |
| employee_skills | employee_id fk, skill_id fk, level smallint null | pk(employee_id, skill_id); index(skill_id) |
| pattern_assignments | id pk, employee_id fk, pattern_id fk, effective_from date, effective_to date null, created_by, created_at | index(employee_id, effective_from desc); service check: no overlapping active ranges; pattern.site_id = employee.site_id |

**Availability, time-off**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| availability_rules | id pk, employee_id fk, weekday int (1..7), kind rule_kind, start_time time null, end_time time null | unique(employee_id, weekday, kind, start_time, end_time) nulls not distinct; `available` rules are same-day windows; no rules for a weekday = "no preference" |
| availability_overrides | id pk, employee_id fk, date date, kind rule_kind, start_time, end_time, note, created_by | unique(employee_id, date, kind) ; index(employee_id, date) |
| time_off_types | id pk, code, name, counts_as_absence bool, archived_at | unique(code) |
| time_off_requests | id pk, employee_id fk, type_id fk, start_date date, end_date date, partial_day partial_day, reason text, status time_off_status, submitted_at, decided_by fk→users null, decided_at, decision_note, created_at, updated_at | check(end_date ≥ start_date); index(employee_id, start_date); index(status, start_date); partial_day≠full only allowed when start_date=end_date |
| time_off_days | request_id fk, employee_id fk, date date, status time_off_status | pk(request_id, date); partial unique (employee_id, date) where status='approved'; index(date) |

**Scheduling**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| schedules | id pk, site_id fk, week_start date (Monday), version int, status schedule_status, supersedes_id fk→schedules null, solver_run_id fk→solver_runs null, created_by fk, created_at, published_by fk null, published_at, archived_at | unique(site_id, week_start, version); partial unique(site_id, week_start) where status in ('draft','published'); check(week_start weekday = 1) |
| schedule_assignments | id pk, schedule_id fk on delete cascade, employee_id fk null (null = open shift), date date, shift_template_id fk, source text (`pattern|solver|manual|swap`), created_by, updated_at | partial unique(schedule_id, employee_id, date) where employee_id not null; unique(schedule_id, date, shift_template_id, coalesce(employee_id,0)); index(schedule_id, date); index(employee_id, date); check(date in schedule week? — horizon is 1 week per schedule row: check date between week_start and week_start+6) |
| solver_runs | id pk, schedule_id fk null, site_id fk, week_start date, status text (`queued|running|succeeded|failed|cancelled`), params jsonb (time limits, weights, seed), solver_version text, objective_value numeric null, stats jsonb (per-team solve ms, optimality, shortfall, stability_pct, fairness_spread), started_at, finished_at | index(schedule_id), index(site_id, week_start) |
| swap_requests | id pk, schedule_id fk (published), requester_employee_id fk, requester_assignment_id fk, target_employee_id fk null, target_assignment_id fk null, kind swap_kind, status swap_status, reason, created_at, accepted_at, decided_by fk null, decided_at, decision_note, expires_at | index(status, created_at); index(requester_employee_id); index(target_employee_id); check(kind='giveaway' → target_assignment_id is null) |

**Demand & forecast**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| demand_history | id pk, team_id fk, job_role_id fk, shift_block_id fk, date date, required_headcount int, source (`manual|import`), updated_by, updated_at | unique(team_id, job_role_id, shift_block_id, date); check(required_headcount ≥ 0, ≤ 1000); index(date), index(team_id, date); team/blocks must share site (service check). Retention 3 years (purge job). |
| forecast_runs | id pk, site_id fk null (null = all), horizon_start date, horizon_end date, method forecast_method, params jsonb, status text, wmape numeric null, mae numeric null, bias numeric null, created_by, created_at, finished_at | index(site_id, created_at desc) |
| forecasts | id pk, run_id fk on delete cascade, team_id fk, job_role_id fk, shift_block_id fk, date date, required_headcount int, p10 numeric, p90 numeric, method forecast_method | unique(run_id, team_id, job_role_id, shift_block_id, date); index(team_id, date) |
| forecast_overrides | id pk, team_id fk, job_role_id fk, shift_block_id fk, date date, required_headcount int, reason, created_by, updated_at | unique(team_id, job_role_id, shift_block_id, date) |
| forecast_evaluations | id pk, run_id fk on delete cascade, team_id fk, job_role_id fk, shift_block_id fk, eval_date date, predicted numeric, actual int, abs_error numeric | unique(run_id, team_id, job_role_id, shift_block_id, eval_date); index(run_id) |

**Ops**

| Entity | Key fields | Constraints / indexes |
|---|---|---|
| import_batches | id pk, type import_type, status import_status, filename, stored_path, sha256, size_bytes, row_count, valid_count, error_count, warning_count, mapping jsonb, options jsonb (`allow_partial`, `deactivate_missing`), job_id fk null, created_by, created_at, validated_at, committed_at, result jsonb | index(created_by, created_at desc); partial unique(type, sha256) where status='committing' |
| import_rows | id bigserial pk, batch_id fk on delete cascade, row_number int, raw jsonb, normalized jsonb, status text (`valid|warning|error|committed|skipped`), action text (`create|update|skip|error`), errors jsonb | index(batch_id, status); unique(batch_id, row_number) |
| jobs | see section 3 | unique(idempotency_key) where not null; partial unique(kind, scope_key) where status in ('queued','running'); index(status, priority, run_after) |
| notifications | id pk, user_id fk, kind text, title, body, link text, payload jsonb, read_at, created_at | index(user_id, read_at, created_at desc) |
| alert_rules | id pk, kind text (`coverage_below|forecast_wmape_above|overtime_above|fairness_spread_above|open_shifts_above`), scope jsonb (site/team), threshold numeric, enabled bool, updated_by, updated_at | unique(kind, scope) |
| attendance_records | id pk, schedule_assignment_id fk, employee_id fk, date date, status attendance_status, hours_worked numeric(5,2) null, note, recorded_by, recorded_at | unique(schedule_assignment_id); check(hours_worked between 0 and 24); index(employee_id, date) |
| settings | key pk, value jsonb, updated_by, updated_at | keys: `org`, `schedule.defaults`, `forecast.defaults`, `overtime.rules`, `update_check`, `backup` |

**State machines**
- Schedule: `draft` → (`publish`) → `published` → (`archive` on later version publish, or manual archive) → `archived`. Draft edits allowed in place; published immutable; editing published requires "new version" action creating a draft with `version+1`, `supersedes_id`. Publishing validates constraints; invalid transitions return 409 `invalid_transition`.
- Time-off: create → `submitted`; `submitted` → `approved` | `declined` | `cancelled` (owner, before decision); `approved` → `cancelled` (Admin only, audited, blocked if shift already in published schedule — must go through schedule new version); approved writes `time_off_days` atomically, conflict with an existing approved day returns 409 `time_off_overlap`. All other transitions 409.
- Swap: create (validated against published schedule and requester is owner) → `open`; `open` → `withdrawn` (requester) | `expired` (worker, past expires_at) | `accepted` (target, only if target matches or is open-pickup for giveaway); `accepted` → `pending_approval` (always recorded) → `approved` | `declined` (Analyst/Admin); if Q1 resolves to auto-approve, `pending_approval` → `approved` is system-driven after hard-constraint check. On `approved`: if the affected week is published, system creates a new draft schedule version applying the swap and notifies Analyst; the published version is never mutated.

**Demand history & forecast grain:** history = one daily row per `(team, job_role, shift_block)`; series key identical to forecast and override key; forecast rows daily for `horizon_start..horizon_end` inclusive.

---

## 5. RBAC permission matrix

Notation: Full = create/read/update/delete; CRU = no hard delete (archive/soft only); R = read; `S:` = self-scoped (records owned by/assigned to caller only); `—` = denied (403). Every `/api/v1` route must declare one cell; the matrix below is the complete route-resource list, and a generated test asserts it against the OpenAPI spec. ESS never sees drafts, other employees' assignments, or any colleague data beyond swap-target minimal fields (`display_name`, `team name`, assignment date/shift name for the specific swap).

| Resource | Admin | Analyst | ESS |
|---|---|---|---|
| auth (login/logout/password) | all accounts | own | own |
| users | Full | — | S:R (profile), S:U password |
| sessions | Full (revoke any) | S:list/revoke | S:list/revoke |
| sites | Full | CRU | — |
| teams | Full | CRU | — |
| job_roles | Full | CRU | — |
| skills | Full | CRU | — |
| shift_blocks | Full | CRU | — |
| shift_templates | Full | CRU | — |
| shift_patterns + slots | Full | CRU | — |
| employees | Full | CRU | S:R |
| employee_skills | Full | CRU | S:R |
| pattern_assignments | Full | CRU | — |
| availability_rules / overrides | Full | R + U (on-behalf, audited) | S:Full |
| time_off_types | Full | R | R |
| time_off_requests | Full (incl. cancel approved) | R + approve/decline | S:C, S:R, S:cancel(submitted) |
| schedules | Full (delete draft only) | CRU + generate/publish/archive | S:R own assignments from published only (`/me/schedule`) |
| schedule_assignments | Full | CRU | S:R (published only) |
| solver_runs | R + start/cancel | R + start/cancel | — |
| swap_requests | Full + decide | R + decide | S:create (requester), S:accept (target), S:withdraw, S:R |
| demand_history | Full | Full | — |
| forecast_runs / forecasts / evaluations | R + run | R + run | — |
| forecast_overrides | CRU + delete | CRU + delete | — |
| reports (coverage, fill rate, absences, hours/overtime, scheduled vs actual, exports) | R | R | — |
| attendance_records | CRU | CRU | S:R |
| insights + alert_rules | R + configure | R + configure | — |
| import_batches / import_rows / files | Full (all types) | Full for workforce types, `users` type denied | — |
| notifications | S:Full | S:Full | S:Full |
| settings | Full | R | — |
| audit_log | R + export | R (workforce/schedule/import/forecast actions) | — |
| backups | create/status/download | — | — |
| update_check | R + run | — | — |
| jobs | R + cancel any | R + cancel (workforce/forecast/schedule/import scopes) | — |
| system health/version | R | R | — |

Rules: (1) ESS endpoints under `/me/*` are the only ESS-mutating routes except auth; they ignore any client-supplied `employee_id` and bind to the session's user. (2) Admin cannot read another user's password or tokens. (3) An Analyst may not modify the role or active flag of users. (4) Deleting the last active Admin is rejected. (5) All denied attempts on mutating routes are audited.

---

## 6. Scale & performance targets (up to 10,000 associates, multi-site)

| Area | Target | Mechanism |
|---|---|---|
| API latency | list/detail p95 < 300 ms at 10k seed | keyset/offset pagination default 50, max 100; covering indexes above; pool 10; `EXPLAIN` check in perf tests |
| Solver decomposition | per (team, ISO week) sub-model, 15–30 associates typical | independence because employees belong to one team; parallel sub-models = `SOLVER_PARALLELISM` (6 at 10k, 2 at 1k) |
| Solver time | typical sub-model ≤ 2 s, P95 ≤ 10 s, hard cap 30 s (`max_time_in_seconds=30`, configurable cap 60) | single-thread CP-SAT; fixed seed `sha256(solver_version|site|team|week_start)`; deterministic; warm start hint from pattern assignment + previous published week |
| Schedule job budget | one site-week at 10k (≈500 team-weeks) P95 ≤ 5 min; 10k all-sites 4 weeks ≤ 15 min P95; incremental single team-week regenerate ≤ 60 s | persist results per team as solved; job progress in team-weeks; cancel check between teams |
| Fallback | if sub-model hits cap, accept best feasible/pattern-based solution and mark `stats.fallback=true` | pattern assignment is always feasible; shortfall reported |
| Import | 10k rows validate ≤ 60 s, commit ≤ 120 s; 50k rows validate ≤ 5 min | streaming parse, 1,000-row staging batches with checkpoints, single commit transaction ≤ 25k rows |
| Forecast | full 10k run (≤ ~7,500 series × 4 weeks horizon + 28-day backtest) ≤ 5 min | numpy per-series vectorized; chunked by site; one job per site or all-sites job |
| Demand storage | 3 years × ~7,500 series ≈ 8M rows | bigint pk, composite unique index, yearly `date` range queries; partition by year only if perf test exceeds p95 |
| UI | ESS "my schedule" p95 < 500 ms; every list paginated (max 100); schedule grid loads one week per request | server-side pagination/filter; no client-side full-table loads |
| DB connections | api 10, worker 10, migrate 1 | pool settings; `max_connections=100` |

---

## 7. Deployment and upgrade contract

**Install flow (target < 60 min on a fresh VM with Docker Engine + Compose plugin; assumes Linux, amd64/arm64):**
1. `git clone` release tag (or download release archive) to `/opt/libreschedule`.
2. `./deploy/install.sh` checks Docker/Compose versions, free disk (≥ 20 GB), ports 80/443 free.
3. Script generates `.env` from `.env.example` with random secrets (mode 0600), prompts for `LIBRESCHEDULE_BASE_URL`, `ACME_EMAIL` optional, TLS mode (`selfsigned|caddy_internal|provided_cert`), `LIBRESCHEDULE_DATA_DIR`.
4. `docker compose pull` (prebuilt pinned tags; `--image-tag` override allowed).
5. `docker compose up -d postgres` and wait for healthy.
6. `docker compose run --rm migrate` (applies Alembic to head, advisory lock).
7. `docker compose up -d api worker web`.
8. `./deploy/init-admin.sh` creates first Admin; prints one-time password once; user must change it at first login.
9. Script waits for `/readyz` on `api` and `web` HTTP 200, prints URLs and service statuses.
10. Post-install checks: `./deploy/upgrade-notify.sh` optional host cron line printed; backup cron line printed (`backup.sh` daily 02:00 site-local default); docs link shown.

**`.env` variables (single source):** `LIBRESCHEDULE_IMAGE_TAG`, `LIBRESCHEDULE_BASE_URL`, `LIBRESCHEDULE_DATA_DIR`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL` (derived, internal), `SESSION_SECRET`, `ENCRYPTION_KEY`, `SESSION_IDLE_HOURS` (12), `SESSION_ABSOLUTE_HOURS` (168), `API_WORKERS` (2), `SOLVER_PARALLELISM` (6), `SOLVER_TEAM_WEEK_TIME_LIMIT_S` (30), `WORKER_POLL_SECONDS` (2), `JOB_MAX_ATTEMPTS` (3), `UPLOAD_MAX_MB` (50), `UPLOAD_RETENTION_DAYS` (30), `BACKUP_RETENTION_DAYS` (7), `UPDATE_CHECK_ENABLED` (per Q7), `TLS_MODE`, `ACME_EMAIL`, `LOG_LEVEL`, `TZ` (container timezone = UTC; site timezones live in DB).

**Migrations:** Alembic only; forward-only; no automatic downgrades; `migrate` is the only process that runs `alembic upgrade head`; `api`/`worker` refuse to start work if schema revision ≠ head (readiness fails, worker idles). Upgrade must run backup first or refuse unless `--skip-backup` explicit.

**Backups:** `deploy/backup.sh` writes `backups/<UTC timestamp>/db.dump` (`pg_dump -Fc`) + `uploads.tar.zst` + `manifest.json` (versions, sha256, row-count summary) + `.sha256` checksums; retention pruning per `BACKUP_RETENTION_DAYS`; runnable from host cron and as a `backup` job kind (used by upgrade and admin UI). `deploy/restore.sh <dir>` requires empty target DB (or `--force` after uploading current state), restores dump, verifies row counts against manifest, restores uploads, prints migrated revision; restore into a clean stack is an automated CI drill (AC-22).

**Healthchecks:** postgres `pg_isready`; migrate none (exit code); api `/readyz` (checks DB round-trip, schema head, session table writable); worker heartbeat row refreshed ≤ 30s, endpoint `/readyz` on worker's minimal HTTP if exposed internally, else compose healthcheck runs `python -m libreschedule.worker.health`; web checks Caddy responds 200 on `/healthz` proxy target.

**Version check:** `api` or scheduled job queries `https://api.github.com/repos/<repo>/releases/latest` (URL configurable), 5 s timeout, daily, stores `{latest, checked_at, compare_url}` in `settings.update_check`; UI shows banner for Admin only; failures are silent and never block; no version/install data is sent.

**Upgrade path:** v1 = `deploy/upgrade.sh [--tag X]`: preflight (disk, compose), backup, `docker compose pull`, `run migrate`, rolling `up -d api worker web` (brief downtime accepted), post-check `/readyz`, print rollback instruction (restore backup + set previous `LIBRESCHEDULE_IMAGE_TAG`). One-click in-UI upgrade deferred until upgrade script has shipped for ≥ 2 releases; when added it must: require Admin session + CSRF + typed confirmation, refuse if update check disabled, pin image digests from a signed release manifest, never execute code from GitHub metadata, and remain disable-able by env flag.

---

## 8. Import contract

**Wizard stages (one job per stage; all resumable, all audited):** 1 Upload (CSV/XLSX, ≤ 50 MB) → 2 Parse + type detect (user selects type; template download offered) → 3 Column mapping (auto-suggest by header name; saved per type in `settings`) → 4 Validate (staging rows written to `import_rows`, row-level errors/warnings) → 5 Dry-run preview (counts create/update/skip/error, first 50 diffs, blocking rule `error_count > 0` unless partial) → 6 Commit (explicit user confirmation; re-verifies sha256; executes in dependency order) → 7 Report (summary + downloadable error CSV: `row_number,column,code,message`).

**Formats:** `.csv` (UTF-8, comma, header row required, no merged cells) and `.xlsx` (first sheet, single header row). Templates downloadable as both.

**Template columns (`*` = required):**

| Type | Columns |
|---|---|
| sites | site_code*, name*, timezone* (IANA), address |
| teams | team_code*, name*, site_code* |
| job_roles | role_code*, name* |
| skills | skill_code*, name* |
| shift_blocks | block_code*, name*, site_code*, start_time* HH:MM, end_time* HH:MM |
| shift_templates | template_code*, name*, site_code*, block_code*, start_time*, end_time*, break_minutes*, required_skill_code |
| shift_patterns | pattern_code*, name*, site_code*, team_code, cycle_weeks* |
| pattern_slots | pattern_code*, week_index* (0-based), weekday* (Mon..Sun), template_code (blank = off) |
| employees | employee_number*, first_name*, last_name*, email, site_code*, team_code*, role_code*, employment_status, contracted_hours_per_week*, max_hours_per_week, seniority_date YYYY-MM-DD, create_ess_account (true/false, default false); **no pay columns accepted — file with such headers is rejected with `payroll_columns_not_supported`** |
| employee_skills | employee_number*, skill_code*, level |
| pattern_assignments | employee_number*, pattern_code*, effective_from*, effective_to |
| availability | employee_number*, weekday* (Mon..Sun), kind* (available/unavailable), start_time, end_time |
| time_off | employee_number*, type_code*, start_date*, end_date*, partial_day (full/am/pm) |
| demand_history | date*, team_code*, role_code*, block_code*, required_headcount* |
| attendance | employee_number*, date*, status* (worked/absent/no_show/partial), hours_worked |
| users (Admin only) | email*, role_code*, employee_number, display_name |

**Validation rules:** header mapping complete for all required columns; dates ISO `YYYY-MM-DD`; times `HH:MM` 24h local to site; referenced codes must exist **or** be created earlier in the same batch's dependency order (master data only: sites→teams→job_roles/skills→shift_blocks→shift_templates→shift_patterns→pattern_slots; employees by `employee_number` upsert; never auto-create roles/users/time-off types); cross-field checks (`end_time > start_time` unless template crosses midnight and duration matches, `max ≥ contracted`, weekday/kind/time consistency, effective range not overlapping another active range for the same employee, team.site = employee.site); uniqueness within file (duplicate natural key = error with both row numbers); unknown columns = warning and ignored; empty rows skipped. Warning does not block commit; error does (unless partial).

**Error reporting:** `import_rows` plus UI table filtered by error, CSV export; error codes are stable strings (e.g. `missing_required`, `bad_date`, `unknown_site`, `dup_key`, `overlap`, `contract_violation`, `payroll_columns_not_supported`).

**Dedupe/idempotency:** natural keys: codes per scope, `employee_number`, `(team, role, block, date)`. Upsert on natural key; re-committing the same file is a no-op (rows report `skip`). Re-uploading identical `(type, sha256)` of a previously committed batch warns "already imported at <time>" and requires an explicit checkbox. No implicit deletes: missing rows in a new file are untouched unless `deactivate_missing=true` (supported only for teams/employees; sets `archived_at`/`inactive`).

**Partial commit:** default atomic — any error blocks commit and commit transaction rolls back completely. `allow_partial=true` (explicit opt-in checkbox, recorded in `batch.options` and audit) commits only valid rows, skips erroneous rows, reports them; for multi-entity batches it commits per dependency level within one transaction.

**Account provisioning:** employees import with `create_ess_account=true` (or explicit action) creates `users` (role `ess`, linked by employee_id) and a `user_tokens` invite token (7-day expiry) only if email present; invite URLs are returned in the batch result for the Admin/Analyst to distribute; no passwords are ever imported, generated in plaintext, or logged. Re-running import for an existing linked employee does not recreate the account.

---

## 9. API and security baseline

- **Contract:** `/api/v1` only; OpenAPI 3.1 committed; every endpoint has operationId, request/response schema, auth requirement, permission annotation (`x-permission: resource:action`); `make api-check` fails if generated spec ≠ committed spec; frontend uses generated client only (no hand-written fetch paths). Problem+json errors with `type`, `title`, `status`, `code`, `detail`, `errors[]`. Pagination: `?page=&page_size=` (default 50, max 100; ESS endpoints cursor-based `?cursor=`), responses `{items, total, page, page_size}`. Filtering by site/team/date range on list endpoints. `Idempotency-Key` header honored on import commit, schedule publish, generate.
- **Auth:** cookie sessions (AD-6). Login returns `Set-Cookie: ls_session=<opaque>; HttpOnly; Secure (when base URL https, always in prod); SameSite=Lax; Path=/`. CSRF token returned by `GET /api/v1/auth/csrf` and bound to session; required as `X-CSRF-Token` on POST/PUT/PATCH/DELETE. Passwords: Argon2id (m=64 MiB, t=3, p=4), min length 12, no composition rules, checked against a small common-password list shipped in code. Session rotation on login and password change; all sessions revoked on password reset/disable. Logout is POST.
- **Bootstrap/credentials:** no default passwords; init-admin one-time password; invite/reset tokens 256-bit random, stored hashed, single-use, 7-day/1-hour expiry respectively; forced password change when `must_change_password`.
- **Rate limiting:** login 10/min/IP and 5/min/account; 15 consecutive failures → 15 min lockout (DB counters); global per-session 300 req/min for mutating endpoints; 429 with `Retry-After`. In-process buckets (single api replica) + DB-backed lockout counters.
- **Bulk provisioning at 10k:** via employees import + link action in batches of 500 with progress; each account gets an invite token; Admin can download a single CSV of invite links once (audited, short TTL endpoint), or trigger per-user re-invite; ESS users can later self-trigger password reset only if email delivery exists (not in v1 — reset is Admin-initiated).
- **OIDC later:** reserved fields only (AD-24); no code path in v1.
- **Audit events (minimum set):** `auth.login.success`, `auth.login.failure`, `auth.logout`, `auth.lockout`, `auth.password_change`, `user.create|update|disable|invite|reset`, `session.revoke`, `org.<entity>.create|update|archive|delete` (sites, teams, job_roles, skills, shift_blocks, shift_templates, shift_patterns, employees, employee_skills, pattern_assignments, availability on-behalf, time_off_types), `import.upload|validate|commit|cancel`, `time_off.submit|approve|decline|cancel`, `swap.create|accept|approve|decline|withdraw`, `schedule.create|generate|edit|publish|archive`, `solver.start|cancel`, `forecast.run|override.create|override.delete`, `settings.update`, `backup.create|restore`, `update_check.run`. Each carries actor, role, resource, before/after (redacting `password_hash`, tokens), request id, IP.
- **Timezones:** storage UTC `timestamptz`; all business dates are site-local `date`; shift wall-clock times interpreted in `sites.timezone` with DST rules (a nonexistent local time is resolved forward and flagged; ambiguous time resolves to first occurrence, flagged in `stats`); ISO week boundaries are Monday 00:00 site-local; API accepts/returns dates as `YYYY-MM-DD` and timestamps as RFC 3339 with offset; `settings.org.default_timezone` used only where no site applies (Admin UI, audit display).
- **Headers/transport:** HSTS when TLS; `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, strict CSP for SPA (no inline script), frame-ancestors 'none'; CORS disabled (same-origin only); request body size limit 1 MB JSON / 50 MB upload; server errors never include stack traces or SQL.

---

## 10. Acceptance criteria

Each AC is verified by automated tests in CI unless noted; "test plan" column names the primary check (unit/integration/perf under `backend/libreschedule/tests`, compose smoke under `deploy/test-install.sh`, doc check under `scripts/check_docs.sh`).

| AC | Statement | Verified by |
|---|---|---|
| AC-1 | A clean VM with Docker installs using the documented steps with prebuilt images in ≤ 60 min (CI smoke target ≤ 15 min on warm cache) and all services report healthy. | `deploy/test-install.sh` plus timed manual checklist in `docs/install.md` |
| AC-2 | `/healthz` returns 200 without auth; `/readyz` returns 200 only when DB reachable and schema at head, else 503. | integration test `test_health.py` |
| AC-3 | Committed `/api-spec/openapi.yaml` equals spec generated from the app (`make api-check` diff empty); every `/api/v1` route except login/health has auth + `x-permission`; CI fails on drift. | `make api-check` in CI; `test_openapi_contract.py` |
| AC-4 | The section 5 matrix is enforced for every route: generated matrix test asserts allowed (2xx) and denied (403) per role, including ESS cross-employee isolation and draft invisibility. | `test_rbac_matrix.py` (parametrized from matrix fixture) |
| AC-5 | Passwords stored only as Argon2id hashes; session tokens stored hashed; cookies carry HttpOnly + SameSite=Lax (+Secure in prod mode); mutating requests without valid `X-CSRF-Token` return 403. | `test_auth_security.py` |
| AC-6 | Login rate limits return 429 after threshold per IP and per account; lockout recorded and audited; successful login resets counters. | `test_rate_limit.py` |
| AC-7 | Every audit event listed in section 9 is emitted with actor/resource/before-after (secrets redacted); no API updates or deletes `audit_log`; DB trigger rejects direct UPDATE/DELETE. | `test_audit.py` |
| AC-8 | All entities in section 4 exist via Alembic from an empty DB (`alembic upgrade head` succeeds); schema guard test fails if any column/route matching `pay|salary|wage|rate|tax|bonus` exists. | `test_migrations.py`, `test_no_payroll_schema.py` |
| AC-9 | Job queue: enqueue with same `idempotency_key` executes once; failing job retries with backoff up to `max_attempts`; killed worker's job is reclaimed within 180 s; cancel completes within 15 s; progress and errors readable via `/jobs/{id}`. | `test_jobs.py` (subprocess worker kill fixture) |
| AC-10 | Import: 10k-row employee file validates ≤ 60 s and commits ≤ 120 s; dry-run writes no target rows; injected failure during commit leaves zero target changes; error CSV has `row_number,column,code,message`; downloadable templates round-trip through validation with zero errors. | `test_import_pipeline.py`, `test_perf_import.py`, `test_templates.py` |
| AC-11 | Employee import with provisioning creates ESS users + single-use 7-day invite tokens; no plaintext password appears in DB, logs, or API responses; re-import does not duplicate accounts. | `test_bulk_provisioning.py` |
| AC-12 | Time-off state machine rejects invalid transitions with 409; approval writes day claims; overlapping approved request returns 409 `time_off_overlap`; ESS submit/cancel and Analyst approve/decline flows work end to end. | `test_time_off.py` |
| AC-13 | Demand history rejects duplicate grain; re-importing identical CSV creates no duplicate rows and reports skips; partial-day and multi-day time-off correctly express availability for scheduling queries. | `test_demand_history.py`, `test_availability_resolution.py` |
| AC-14 | Forecast run on fixture produces daily rows per series with p10/p90, applies overrides without overwriting them on recompute, writes backtest MAE/WMAPE/bias, is deterministic for identical inputs, and completes ≤ 5 min on the 10k synthetic dataset. | `test_forecast.py`, `test_perf_forecast.py` |
| AC-15 | Schedule lifecycle enforced: one draft-or-published row per (site, week_start); publish freezes assignments; editing published requires new version with `supersedes_id` and archives old on publish; ESS `/me/schedule` returns published data only. | `test_schedule_lifecycle.py` |
| AC-16 | Solver fixtures prove hard constraints (availability, approved time-off, required skill, one shift/day, max hours/week, max consecutive days, fixed pattern) are never violated, shortfalls become open shifts, identical inputs+seed give byte-identical assignment sets, and per-team-week solve P95 ≤ 10 s (hard cap 30 s). | `test_solver_constraints.py`, `test_solver_determinism.py`, `test_perf_solver.py` |
| AC-17 | Site decomposition runs sub-models in parallel with progress updates, applies warm-start hints, reports `stability_pct` and `fairness_spread` in `solver_runs.stats`, and 10k 4-week generation finishes ≤ 15 min P95 on reference hardware. | `test_solver_orchestration.py`, `bench/solver_10k.py` |
| AC-18 | Swap state machine enforces legal transitions; target sees only minimal swap-target fields; approval to a published week creates a new draft schedule version and never mutates the published row; swap approval path matches Q1 outcome. | `test_swaps.py` |
| AC-19 | Reports reconcile with seeded fixtures for coverage %, fill rate, absences, hours, overtime hours (per configured rule), scheduled vs actual; responses contain no monetary field; site/team/date filters work. | `test_reports.py` |
| AC-20 | Insights compute forecast accuracy, demand variability, fairness, trend from fixtures; alert rules trigger notifications and are deterministic. | `test_insights.py` |
| AC-21 | Notifications created on schedule publish, time-off decision, swap state change, alert trigger; list/read/unread endpoints scoped to owner. | `test_notifications.py` |
| AC-22 | `backup.sh` produces dump + uploads archive + manifest with checksums; `restore.sh` into clean volumes reproduces row counts and revision; update check uses a mocked GitHub response, respects disable flag, times out at 5 s, and performs no download or execution. | `deploy/test_restore_drill.sh`, `test_update_check.py` |
| AC-23 | All list endpoints cap page size at 100 and paginate; seeded 10k-employee list and search p95 < 300 ms in perf test; ESS schedule p95 < 500 ms. | `test_pagination.py`, `test_perf_api.py` |
| AC-24 | DST fixtures (America/New_York, Europe/Berlin) produce correct local dates, week boundaries, and shift wall-clock instants across spring-forward/fall-back. | `test_timezones.py` |
| AC-25 | `docs/install.md`, `upgrade.md`, `backup-restore.md`, `rbac.md`, `api-quickstart.md` exist and all shell commands named in them exist and pass `--help`; `scripts/check_docs.sh` green. | `scripts/check_docs.sh` in CI |

---

## 11. Build slicing (ordered; one builder loop each, with tests)

| # | Feature id | Scope (one line) | Depends on |
|---|---|---|---|
| 1 | `repo-scaffold-ci` | Monorepo, LICENSE/SPDX, compose skeleton (postgres/api/web/migrate), FastAPI app with `/healthz` `/readyz`, React+Vite shell, Alembic baseline, CI (lint, mypy, unit, openapi diff). | — |
| 2 | `auth-sessions-rbac` | `roles`, `users`, `sessions`, `user_tokens`, Argon2id, cookie sessions, CSRF, login rate limit/lockout, permission map + matrix tests, `audit_log` core + append-only trigger, invite/reset tokens. | 1 |
| 3 | `web-shell-auth` | SPA login/logout, CSRF handling, session bootstrap, role-based nav, Admin user list/create/disable/invite/reset UI. | 2 |
| 4 | `job-queue-worker` | `jobs` table, worker runner (SKIP LOCKED, NOTIFY+poll, retries, heartbeat, reclaim, cancel, progress), `/jobs/{id}`, worker healthcheck, one-shot `migrate` wiring. | 1 |
| 5 | `org-config` | Sites, teams, job_roles, skills, shift_blocks, shift_templates, shift_patterns + slots: schema, services, CRUD APIs, validation, Admin+Analyst UI screens, tests. | 2, 3 |
| 6 | `workforce-registry` | Employees, employee_skills, pattern_assignments with effective-date overlap rules, archive semantics, search/pagination, API + UI. | 5 |
| 7 | `import-engine` | Generic import batch lifecycle: upload, parse, mapping, staging, validation, dry-run, atomic/partial commit, error CSV, templates download, wizard UI, retention purge job; tests with fixtures and injected failures. | 3, 4 |
| 8 | `import-org-accounts` | Importer adapters for all section 8 types (workforce types; `users` type Admin-only), dependency ordering, dedupe/idempotency, ESS account bulk provisioning with invite links. | 6, 7 |
| 9 | `availability` | availability_rules/overrides schema + APIs, weekly-window validation, ESS self endpoints, Analyst on-behalf edits (audited), UI. | 6 |
| 10 | `time-off` | Types, requests state machine, day claims, overlap enforcement, ESS submit/cancel, Analyst approve/decline, notifications on decision, UI, tests. | 6, 3 |
| 11 | `demand-history` | Demand history schema + manual entry API/UI, CSV adapter, bulk upsert, grain validation, retention job. | 5, 8 |
| 12 | `forecast-engine` | forecast_runs/forecasts/overrides/evaluations, dow+trend model with intervals and backtest, run job, override APIs, UI, determinism + perf tests. | 4, 11 |
| 13 | `schedule-store-lifecycle` | Schedules, assignments, versioning, draft/publish/archive/supersede transitions, manual edit API/UI, diff view, open shifts, `/me/schedule` read (no solver). | 6, 9, 10 |
| 14 | `solver-core` | CP-SAT team-week model: hard constraints, weighted soft objectives, seed/determinism, solver_runs, constraint + determinism + fixture tests, pattern-based fallback solution. | 13 |
| 15 | `solver-orchestration` | Site-week decomposition, parallelism, time caps, warm start from previous week, progress/cancel, stats persist (shortfall, stability, fairness), incremental team-week regeneration, perf benchmark. | 14, 4 |
| 16 | `ess-schedule-swaps` | ESS my-schedule published-only UI, notifications feed, swap_requests state machine with constraint checks, target minimal-view API, approval/auto-approve per Q1, new-version draft creation on approval. | 13, 10, 3 |
| 17 | `reports-core` | Coverage, fill rate, absences, hours/overtime hours, scheduled vs actual; attendance_records + attendance importer; filters, pagination, CSV export, reconciliation tests. | 13, 10 |
| 18 | `insights-alerts` | Forecast accuracy views, demand variability, fairness, trend, alert_rules + evaluation job + notifications, UI. | 12, 15, 17 |
| 19 | `ops-admin` | Settings API/UI, backup job + scripts status, restore runbook hooks, update check + banner, audit viewer, system status page. | 2, 4 |
| 20 | `deploy-release` | `install.sh`, `upgrade.sh`, `init-admin.sh`, `backup.sh`, `restore.sh`, sizing profiles, docs set, `test-install.sh`, restore drill in CI, release image tagging. | 1–19 |

MVP cut line after slice 19 (fully usable without slice 19's UI extras if needed); slice 20 gates public release. Each slice ships its own Alembic migration, OpenAPI update, permission rows in the section 5 test fixture, and tests; no slice may edit a published contract without updating this document.
