# Feature: B18 — Solver orchestration

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)
**Plan ref:** `docs/plan/03-build-plan.md` B18 (F#15) · Depends: B17, B04 (B16 schedule store)
**Foundation refs:** `spec/features/foundation/contract.md` F#15/AC-17, AD-4/AD-15, §3 (job queue/worker), §4 (solver_runs, schedules), §6 (solver budget), §9 (audit/Idempotency-Key/problem+json).
**B17 refs:** `spec/features/b17-solver-core/contract.md`, `backend/libreschedule/services/solver.py` (`solve_team_week`, `KIND_SOLVER_RUN=solver.run`, per-team scope_key `solver:schedule:{schedule_id}:team:{team_id}`, seed/warm-start from prior published week+pattern, cooperative cancel).

## Behavior
An Admin/Analyst can generate a full **site-week** draft schedule by fanning out deterministic per-team solves (B17) across all active teams in the site. The orchestration runs team sub-models with bounded parallelism, reports progress in team-weeks, supports cooperative cancel within 15 s, and records aggregate stats. An Admin/Analyst can also **incrementally regenerate** a single team-week inside an existing draft without re-solving other teams.

## Acceptance criteria
1. **AC-B18-1 (site-week fan-out):** Starting a site-week solve for a draft schedule enumerates active teams for the schedule site and runs a B17 team-week solve for each (skipping/recording teams with no eligible employees/templates as empty success with stats). Every team outcome is persisted as a `solver_runs` row (status/stats) linked to the schedule context; schedule `solver_run_id` reflects the latest orchestration run.
2. **AC-B18-2 (bounded parallelism):** Team sub-models execute with concurrency `min(SOLVER_PARALLELISM, team_count)` (default from env `SOLVER_PARALLELISM`, 6 at 10k profile / 2 at 1k; configurable). Each sub-model uses B17 single-thread CP-SAT determinism (seed = `sha256(solver_version|site|team|week_start)`). Total concurrent DB sessions/workers stay within configured pool limits.
3. **AC-B18-3 (time caps):** Per-team cap defaults to 30 s (max 60 s) per B17; the site-week orchestration enforces an overall wall-clock cap (configurable, default derived from `SOLVER_SITE_WEEK_TIME_LIMIT_S` or plan budget) and marks unfinished teams as `failed`/`cancelled` with reason `site_week_time_cap` when the cap is hit. No run exceeds its configured cap.
4. **AC-B18-4 (warm start / determinism):** Each team solve uses B17 warm-start inputs (effective pattern assignment + previous published week for same team) and the fixed seed; same inputs/config/version produce identical per-team assignment sets and identical aggregate stats.
5. **AC-B18-5 (progress in team-weeks):** The orchestration job reports progress as completed/total team-weeks (e.g. `progress_pct`, message `{completed}/{total} team-weeks`) updated after each team finishes; polling `GET /jobs/{id}` shows monotonic progress until terminal state.
6. **AC-B18-6 (cancel <= 15 s):** Cancel requested on the orchestration job (or API cancel) cooperatively stops dispatching new team solves and cancels in-flight team work; the orchestration reaches terminal `cancelled` within 15 s and no further team writes occur after cancellation is recorded.
7. **AC-B18-7 (aggregate stats):** Orchestration result/stats include per-team and aggregate `shortfall_total`, `assigned_count`, `open_shift_count`, `fallback`/fallback count, `stability_pct` (mean over teams with prior week; null when none), `fairness_spread` (aggregate/per-metric summary), `teams_total/succeeded/failed/cancelled`, `wall_time_s`, and `solver_version`. Any team fallback is surfaced as `fallback=true` at aggregate level.
8. **AC-B18-8 (incremental team-week regenerate):** Admin/Analyst can regenerate a single team-week for a draft schedule via existing B17 team solve path (`POST /api/v1/solver-runs` or equivalent service call) without mutating other teams' assignments; scope conflict rules prevent duplicate active runs for the same team-week. Result updates only that team's unlocked solver rows.
9. **AC-B18-9 (10k 4-week budget):** A benchmark harness generates/solves a synthetic 10k-associate, 50-site/500-team dataset for 4 weeks and asserts P95 wall-clock <= 15 min on reference hardware profile (A6: 4-8 vCPU, 16 GB RAM, SSD); the harness records machine profile, params, and per-team timing distribution. It is runnable as a perf-marked test/bench script, not part of default CI unit suite.
10. **AC-B18-10 (RBAC/audit/errors):** Only Admin/Analyst can start/cancel site-week orchestration; ESS denied (403/404 per matrix). `solver.start`/`solver.cancel` audit events recorded (aggregate run id/scope, actor, no secrets). Invalid state (non-draft, missing site/schedule) returns 404/409/422 problem+json.

## Non-goals
- No new solver constraints/objectives beyond B17 (fairness/OT rules unchanged).
- No automatic publish; writes draft assignments only.
- No UI (B19) and no swap/approval flows (B22/B23).
- No cross-team optimization (teams remain independent sub-models per AD-15).
- No payroll/money concepts.

## Interfaces / data
- **Job:** new kind `solver.run_site_week` (name final in impl) with payload `{schedule_id, site_id, week_start, params, requested_by, idempotency_key}`; scope_key `solver:site_week:schedule:{schedule_id}` (one active site-week run per draft schedule). Handler fans out to B17 `solve_team_week` per team using bounded parallelism; each team uses existing `solver.run` scope semantics or an internal direct call that still records `solver_runs` per team.
- **API:** Admin/Analyst endpoint to start site-week solve (e.g. `POST /api/v1/schedules/{id}/solve` or `POST /api/v1/solver-runs` with site scope) returns 202 + orchestration job id; cancel via existing jobs/solver-run cancel path. Read via `GET /jobs/{id}` and solver-runs list filtered by schedule/site/week. Idempotency-Key supported.
- **Data model:** prefer no new table. Reuse `jobs` (progress/result), `solver_runs` (per-team rows, params/stats), `schedules.solver_run_id`. If an aggregate parent `solver_runs` row is needed for API/listing, add only additive nullable fields via forward-only migration (recorded in impl); otherwise aggregate lives in job result.
- **Config/env:** `SOLVER_PARALLELISM` (int, default 6), `SOLVER_TEAM_WEEK_TIME_LIMIT_S` (existing), optional `SOLVER_SITE_WEEK_TIME_LIMIT_S` (overall cap). Settings keys read per B17 (`schedule.constraints`, `solver.defaults`).
- **Concurrency safety:** each parallel team solve uses its own DB session/transaction; no shared mutable ORM state across threads/processes. Fan-out respects Postgres connection pool (api/worker pool limits from §6/§3).
- **Progress/cancel:** job heartbeat/progress updated per team completion; cancel flag checked before dispatching each team and propagated to in-flight team runs (cooperative, <=5 s check interval inside B17 + orchestrator join timeout budget <=15 s total).

## Test plan
- `backend/libreschedule/tests/integration/test_solver_orchestration.py` — site-week fan-out creates per-team solver_runs/assignments for all active teams; aggregate stats; progress messages; cancel stops remaining teams and finishes <=15 s; non-draft/invalid scope returns problem+json; RBAC (Admin/Analyst allowed, ESS denied).
- `backend/libreschedule/tests/integration/test_solver_incremental.py` — regenerating one team-week updates only that team, leaves other team assignments unchanged; duplicate active scope rejected (409).
- `backend/libreschedule/tests/unit/test_solver_orchestration_stats.py` — aggregate stats computation (shortfall/stability_pct/fairness_spread/fallback rollup, empty-team handling).
- `backend/libreschedule/tests/perf/bench_solver_10k.py` (or `bench/solver_10k.py` per foundation) — synthetic 10k/50-site/500-team/4-week benchmark harness; records timings; asserts P95 <= 15 min on reference hardware profile; marked perf/manual.
- `backend/libreschedule/tests/integration/test_solver_job.py` (extend) — `solver.run_site_week` handler registered, scope conflict, cancel/progress.
- Commands (validator): `cd backend && uv run pytest -q tests/unit/test_solver_orchestration_stats.py tests/integration/test_solver_orchestration.py tests/integration/test_solver_incremental.py`; perf bench separately: `cd backend && uv run python -m pytest -q -m perf tests/perf/bench_solver_10k.py` (or script form); `make api-check`; `cd backend && uv run alembic upgrade head` on empty DB (only if additive migration added); CI schema/payroll guards.

## Risk tier
**2 (normal).** Orchestrates existing B17 draft-assignment writes across many teams and adds a new job kind/API path; reversible by cancelling runs and discarding draft. No destructive migration expected (prefer no schema change).

## Rollback
Revert B18 PR; unregister `solver.run_site_week` handler; disable site-week start endpoint. Existing per-team `solver.run` (B17) remains usable for incremental regenerate. Any additive migration follows forward-only policy (roll forward) — prefer none.

## Owner decisions (2026-12-30)
1. **Parent run record shape:** Use an aggregate parent `solver_runs` row for the site-week run (kind = site-week; `team_id` omitted/null in params, site+week scoped) storing aggregate stats + per-team result summary in `stats` jsonb. B17 per-team `solver_runs` rows remain for team runs. One orchestration job id tracks the site-week run; `schedules.solver_run_id` reflects the latest orchestration (aggregate) run.
2. **Parallel execution model:** Use a thread pool with per-thread DB sessions (engine-backed `Session()` per task) bounded by `SOLVER_PARALLELISM` (default 2). Avoid process-pool/SQLAlchemy pickling issues. Each sub-model keeps B17 single-thread CP-SAT determinism.

## Open decisions
None.
