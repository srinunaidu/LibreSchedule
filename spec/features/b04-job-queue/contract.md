# Feature: B04 — Job queue + worker

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced B04-B11).**
Sources: `docs/plan/03-build-plan.md` §4 B04 / §3 (job queue/worker lands in B04), `spec/features/foundation/contract.md` §3 (AD-4 queue, §8 ops/jobs entity, F#4, AC-9, §6 perf/DB connections). Aligns with B01/B02 conventions (FastAPI, SQLAlchemy 2 sync + psycopg3, Alembic, RFC 7807, `x-permission`, structured JSON logs, append-only audit on mutations).

## 1. Behavior

Background work runs in a dedicated `worker` process backed by the Postgres `jobs` table (no Redis). Producers enqueue jobs; the worker claims and executes them with retries, progress, heartbeat, cooperative cancel, and stale-job reclaim. API clients can read job status/progress/result and request cancellation (permission-scoped). Later slices (import, forecast, schedule, backup, notify) register handlers and use the internal enqueue helper.

## 2. Data model (migration `0004_jobs`)

`jobs` table (foundation §8 names/canonical enum values):

- `id` bigint identity PK.
- `kind` text not null (handler key, e.g. `import.validate`, `forecast.run`; registry-validated).
- `payload` jsonb not null default `'{}'`.
- `result` jsonb null.
- `scope_key` text null (e.g. `import:12`, `forecast:site:3`, `schedule:7`) — used for "one active per scope".
- `idempotency_key` text null.
- `priority` int not null default 100 (lower = higher priority).
- `status` text not null, CHECK in (`queued`,`running`,`succeeded`,`failed`,`cancelled`) — canonical spelling `cancelled` (foundation).
- `attempts` int not null default 0; `max_attempts` int not null default 3 (`JOB_MAX_ATTEMPTS`).
- `run_after` timestamptz not null default now().
- `locked_by` text null (worker instance id); `locked_at` timestamptz null; `heartbeat_at` timestamptz null.
- `progress_pct` smallint not null default 0, CHECK 0..100; `progress_message` text null.
- `cancel_requested` bool not null default false.
- `error` text null (last failure/cancel reason; no secrets/stack traces).
- `created_by` bigint FK→`users.id` null (SET NULL); `created_at`/`updated_at` timestamptz not null default now().
- Indexes/constraints: unique(`idempotency_key`) WHERE idempotency_key IS NOT NULL; partial unique(`kind`,`scope_key`) WHERE status IN ('queued','running'); index(`status`,`priority`,`run_after`); index(`created_by`,`created_at` desc); index(`kind`,`scope_key`).
- No UPDATE/DELETE trigger (jobs are mutable operational rows, unlike `audit_log`); mutations go through service/API and are audited.

## 3. Runner / worker behavior

- **Claim:** transaction claims one job `SELECT ... WHERE status='queued' AND run_after <= now() ORDER BY priority, run_after, id FOR UPDATE SKIP LOCKED LIMIT 1`; sets `status='running', locked_by, locked_at=now(), heartbeat_at=now(), attempts=attempts+1`. Partial unique index prevents duplicate active work per (`kind`,`scope_key`).
- **Wakeup:** `LISTEN jobs_ready` + poll fallback every `WORKER_POLL_SECONDS` (default 2s). Enqueue issues `NOTIFY jobs_ready` after commit.
- **Execution:** handler registry `kind -> callable(ctx, job)` (sync). Handler receives a `JobContext` exposing `set_progress(pct,msg)`, `check_cancel()`/`cancel_requested()`, and DB session; handlers must be idempotent per `scope_key`/payload.
- **Heartbeat:** worker updates `heartbeat_at` (and may refresh `progress_*`) every <=15s while running.
- **Retry/backoff:** on handler exception, if `attempts < max_attempts` set `status='queued', run_after=now()+min(300s, 5s*2^attempts)*(0.8..1.2 jitter), error=<sanitized>`, clear lock fields; else `status='failed', error`, clear lock fields. `error` stores a safe message (no stack/SQL).
- **Reclaim stale:** on startup and each poll cycle, reclaim `status='running'` rows with `heartbeat_at` older than 120s (or `locked_at` older than 120s when heartbeat null) by treating as a failure attempt (increment handled by prior claim; requeue if attempts < max_attempts else fail) — ensures a killed worker's job recovers within 180s.
- **Cooperative cancel:** API sets `cancel_requested=true` (and may notify). Worker checks between steps and at least every 5s / heartbeat tick; handler checks `check_cancel()` at row batches; on cancel request worker records `status='cancelled', error='cancelled', finished timestamps/lock clear` within 15s. Cancel of a queued job transitions it to `cancelled` immediately.
- **Graceful shutdown:** SIGTERM/SIGINT stops claiming new jobs, waits for in-flight handler check/cancel boundary up to a short grace (config), then exits; in-flight job is reclaimed by heartbeat rule if not finished.
- **Progress:** `progress_pct`/`progress_message` updated <=2s during active work; visible via API.

## 4. Process / deployment wiring

- **Entrypoint:** `python -m libreschedule.worker` (module runs the runner loop). Same image as `api`/`migrate`.
- **docker-compose:** add `worker` service (image = api image, command `["python", "-m", "libreschedule.worker"]`, env `DATABASE_URL`/`APP_VERSION`/`LOG_LEVEL` + worker settings, depends_on postgres healthy + migrate completed_successfully, restart unless-stopped). No host port. Healthcheck: `python -m libreschedule.worker.health` exits 0 only when DB reachable and this worker's heartbeat (or a worker heartbeat row) is fresh (<60s); fallback command-form healthcheck allowed. `migrate` remains one-shot before api/worker.
- **Config (env, defaults in `config.py`):** `WORKER_POLL_SECONDS=2`, `JOB_MAX_ATTEMPTS=3`, `JOB_HEARTBEAT_SECONDS=15`, `JOB_STALE_SECONDS=120`, `JOB_CANCEL_GRACE_SECONDS=15`, `WORKER_ID` default hostname+pid.

## 5. API & internal interface

All under `/api/v1`, RFC 7807 errors, auth+CSRF rules per B02 (mutating POST requires CSRF). `x-permission` declared per route.

- `GET /jobs/{id}` (`jobs.read`, `x-permission: jobs.read`) → `JobOut {id,kind,status,progress_pct,progress_message,result,error,attempts,max_attempts,scope_key,created_by,created_at,updated_at,run_after,cancel_requested}`. 404 if missing. Permission scope (owner decision 2026-12-30): Admin can read/cancel all jobs. Analyst can read/cancel jobs whose `kind` is in the Analyst-allowed set (`import.*`, `forecast.*`, `schedule.*`, `solver.*` and workforce-related kinds used by slices, i.e. prefixes matching `ANALYST_AUDIT_ACTION_PREFIXES` plus `solver`/`forecast`/`import`/`schedule`) and jobs they created; Admin-only kinds (e.g. `backup.*`, `system.*`) are hidden from Analyst (404). ESS cannot access jobs (403). Scope is enforced in the service/handler, not only the permission map.
- `POST /jobs/{id}/cancel` (`jobs.cancel`, `x-permission: jobs.cancel`, CSRF required) → requests cooperative cancel. Semantics (owner decision 2026-12-30): idempotent 200 for already-`cancelled`; returns 409 `invalid_transition` for `succeeded`/`failed`. Cancelling `queued` sets `cancelled` immediately; cancelling `running` sets `cancel_requested=true`. Audited as `job.cancel`.
- No public enqueue endpoint in B04. **Internal enqueue helper** `enqueue_job(session, *, kind, payload, scope_key=None, idempotency_key=None, priority=100, max_attempts=None, run_after=None, created_by=None) -> Job` used by later slices; performs INSERT ... ON CONFLICT (idempotency_key) DO NOTHING / returns existing row for idempotent key; emits `NOTIFY jobs_ready`; validates `kind` is registered. Enqueue is audited by the calling domain action (the domain mutation is the auditable event); helper optionally emits `job.enqueue` when called outside a domain wrapper.

Schemas added to `api/v1/schemas.py` (`JobOut`); router `api/v1/jobs.py` included in `api_router`. Permission cells added in `core/permissions.py`: `jobs.read` (admin, analyst), `jobs.cancel` (admin, analyst) with Analyst scope restriction in service.

## 6. Acceptance criteria

| ID | Criterion (maps to AC-9) | Evidence |
|---|---|---|
| AC-B04-1 | `0004_jobs` creates `jobs` with required columns/checks/unique-partial indexes; `alembic upgrade head` from empty DB succeeds (offline SQL + integration). | `test_migrations.py` (extended) asserts table/index/constraints in offline SQL; integration migration test on Postgres. |
| AC-B04-2 | Enqueue with same `idempotency_key` executes once (second enqueue returns existing job; no duplicate active row). (AC-9) | `test_jobs.py` unit/integration: enqueue twice -> one row/idempotent result. |
| AC-B04-3 | A queued job runs to `succeeded` with result/progress updated. (AC-9) | `test_jobs.py` integration: register test handler, enqueue, run worker loop to completion, assert status/progress/result. |
| AC-B04-4 | A failing job retries with backoff up to `max_attempts`, then a subsequent attempt can succeed; exhausted attempts mark `failed` with sanitized error. (AC-9) | `test_jobs.py`: handler fails N-1 times then succeeds -> `succeeded` attempts=N; handler always fails -> `failed` attempts==max_attempts, `run_after` advanced with backoff bounds. |
| AC-B04-5 | A killed worker's running job is reclaimed and completed/failed within 180s (stale heartbeat/lock reclaim). (AC-9) | `test_jobs.py` integration: start worker subprocess, enqueue long job, SIGKILL worker, assert another runner reclaims (heartbeat stale) and job reaches terminal state within 180s (test uses shortened stale interval via config). |
| AC-B04-6 | Cancel: queued job cancels immediately; running job with cooperative handler cancels within 15s; cancel is idempotent for already-cancelled jobs. (AC-9) | `test_jobs.py`: queued cancel; running handler polls `check_cancel()` and exits cancelled within 15s; repeat cancel -> 200/idempotent. |
| AC-B04-7 | Progress and errors readable via `GET /api/v1/jobs/{id}`; permission scoping enforced (Admin any; Analyst only allowed-scope kinds; ESS 403). | `test_jobs_api.py`: GET returns progress/result/error; RBAC matrix asserts 200/403 per role/scope. |
| AC-B04-8 | `POST /api/v1/jobs/{id}/cancel` requires CSRF + `jobs.cancel`; audited as `job.cancel`; invalid transition (cancel succeeded/failed) returns 409 `invalid_transition`. | `test_jobs_api.py` + `test_rbac_matrix.py` (extended) + audit assertion. |
| AC-B04-9 | Worker healthcheck command exits non-zero when DB unreachable / heartbeat stale, zero when healthy; compose `worker` service wired (no host port). | `test_worker_health.py` unit (fake DB/heartbeat) + compose config assertion in test/smoke; `docker-compose.yml` contains worker service. |
| AC-B04-10 | No Redis dependency; only Postgres used for queue/notify. `x-permission` declared for new routes; OpenAPI regenerated/committed. | static check (no redis import/service), `test_openapi_contract.py` / `make api-check`. |

## 7. Test plan

- **Unit (no DB):** backoff calculation + jitter bounds; status transition rules; reclaim decision (stale threshold); permission scope helper (Analyst kind-prefix allowlist); handler registry validation; `JobOut` schema. `python -m pytest -m "not integration"`.
- **Integration (real Postgres, `DATABASE_URL`):** migration upgrade creates `jobs` + indexes; enqueue idempotency/partial-unique active scope; claim SKIP LOCKED (two workers don't double-claim); success/fail-retry/backoff; cancel queued/running; stale reclaim; NOTIFY wakeup (or poll) observed. Use short timings (`JOB_STALE_SECONDS=2`, `JOB_HEARTBEAT_SECONDS=1`, poll 0.2s) to keep tests fast/deterministic.
- **Subprocess worker (integration):** spawn `python -m libreschedule.worker` against test DB, enqueue job, verify completion; SIGKILL worker mid-running-job then start new worker and assert reclaim within configured stale window (AC-9's 180s bound satisfied; test uses tighter window). Mark `integration`.
- **API/RBAC:** `test_jobs_api.py` + extend `test_rbac_matrix.py` for `jobs.read`/`jobs.cancel`; CSRF on cancel; OpenAPI `x-permission` present.
- **Commands:** `python -m ruff check .`; `python -m mypy .`; `python -m pytest -m "not integration"`; `python -m pytest -m integration` (with Postgres); `make api-check`.

## 8. Non-goals

- No jobs list/history UI (Admin UI is B11 System status / queue visibility; only API in B04).
- No cron scheduler beyond existing host cron examples; recurring schedules are a later concern.
- No external broker (Redis/Rabbit/SQS) and no multi-host distributed leader election.
- No per-job authz beyond Admin/Analyst-scope/deny-ESS and no tenant isolation (single-company install).
- No arbitrary shell/remote code execution; only registered in-process handlers.
- No email/webhook delivery; notifications are in-app rows (B21).
- No SLA/metrics backend beyond structured logs + heartbeat/DB.

## 9. Interfaces / config / compatibility

- New env: `WORKER_POLL_SECONDS` (2), `JOB_MAX_ATTEMPTS` (3), `JOB_HEARTBEAT_SECONDS` (15), `JOB_STALE_SECONDS` (120), `JOB_CANCEL_GRACE_SECONDS` (15), `WORKER_ID` (optional). Added to `config.py` and `.env.example`.
- New compose service `worker` (same image) + healthcheck command; `migrate` unchanged (still one-shot). No new published port.
- New permission cells `jobs.read`, `jobs.cancel`; `x-permission` on both routes; OpenAPI + generated TS client updated.
- Audit action: `job.cancel` (and optionally `job.enqueue` when not inside a domain mutation) using existing audit core.
- Backward compatible: additive migration/table/endpoints; existing services unaffected.

## 10. Risk tier

**Tier 2 (normal).** New table + new long-running worker process + compose service; reversible by restoring pre-deploy backup (forward-only migration). No auth/crypto/data-destructive change to existing tables.

## 11. Rollback

Forward-only migration: rollback = restore DB backup taken before deployment and redeploy prior image tag (no in-place downgrade). Because `0004_jobs` is additive, reverting app code to pre-B04 while leaving the table is safe; full rollback per standard deploy/upgrade path removes the worker service.

## 12. Owner decisions (resolved 2026-12-30)

1. **Analyst job visibility scope (RESOLVED):** Admin can see/cancel all jobs. Analyst can list/read/cancel jobs whose `kind` is in the Analyst-allowed set (`import.*`, `forecast.*`, `schedule.*`, `solver.*` and workforce-related kinds used by slices) and jobs they created; Admin-only kinds (`backup.*`, `system.*`) are hidden from Analyst (404). ESS cannot access jobs.
2. **Cancel of terminal jobs (RESOLVED):** Cancel is idempotent 200 for already-`cancelled`; returns 409 `invalid_transition` for `succeeded`/`failed`.
