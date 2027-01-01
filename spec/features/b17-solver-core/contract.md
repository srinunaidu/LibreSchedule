# Feature: B17 — Solver core

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B17 (F#14) · Depends: B16, B04  
**Foundation refs:** `spec/features/foundation/contract.md` AD-15, §4 (schedules, schedule_assignments, solver_runs), §5 (solver_runs R+start/cancel Admin/Analyst; jobs), §6 (determinism/time caps), §9 (audit/problem+json/Idempotency-Key), AC-16; B16 contract (solver_runs read-only placeholder, 501 start/cancel).  
**Owner decisions honored:** Q6 change-request flow unchanged; B16 solver endpoints become real in B17. Q3/Q5 resolved (see Owner decisions).

## Behavior
A deterministic CP-SAT solver builds assignments for one **(team, ISO week)** into a target **draft** schedule. It honors hard constraints, optimizes soft objectives lexicographically, and represents unmet demand as open-shift assignments (`employee_id=null`) rather than infeasibility. The solve is exposed as a service callable by a B04 job handler (`solver.run`) and by Admin/Analyst start/cancel API endpoints (replacing B16 501 stubs). Per-team results are recorded in `solver_runs` with params/stats for auditability and B18 orchestration.

## Inputs / scope
- **Scope unit:** one team + one ISO week (Monday `week_start`) within one site draft schedule. Caller supplies `schedule_id` (draft) and `team_id` (or equivalent scope payload); service resolves site/week from schedule.
- **Data read:** schedule + existing draft assignments (locked rows are fixed inputs), team employees (active, in team), employee skills, pattern assignments/effective pattern slots for the week, shift templates/blocks (site), availability rules/overrides, approved time-off days, demand history/forecast-derived required headcount for the team-week (source selected by caller; missing demand => 0 required, recorded in stats), prior published schedule assignments for same team (stability hint, optional), settings `schedule.defaults` / `overtime.rules` / fairness weights.
- **Output:** upserts solver-owned draft assignments for the team-week (replaces unlocked, non-manual-locked solver rows in scope; preserves locked assignments), creates/updates `solver_runs` row, links `schedules.solver_run_id` to latest run.

## Hard constraints (never violated)
1. **Availability:** no assignment outside employee availability (weekly rules + date overrides; override wins). Default "no rule" = available unless overridden unavailable (per B08 resolution).
2. **Approved time-off:** no assignment on an approved time-off day (full/partial as stored; partial blocks overlapping shift window).
3. **Required skill:** employee must hold the shift template's required skill (if set).
4. **One shift per day:** at most one assignment per employee per date.
5. **Max hours/week:** assigned minutes (shift duration minus break, per template) <= employee `max_hours_per_week` (converted to minutes); missing max => use contracted cap only if configured, else reject solve with 422 `invalid_solver_input`.
6. **Max consecutive days:** no run of assigned days longer than configured max (default from `schedule.defaults`, setting key defined below).
7. **Fixed pattern:** where an effective pattern assignment exists for the date, employee may be assigned only the pattern's slot template for that day (or off if slot is null). Employees without an effective pattern are eligible per other constraints.
8. **Locked/fixed rows:** existing draft assignments with `locked=true` in scope are treated as fixed and must remain unchanged.
9. **Structural:** assignment date within schedule week; template/employee belong to schedule site/team scope.

## Soft objectives (lexicographic priority, highest first)
1. **Minimize uncovered demand shortfall** (required headcount minus filled, per day/role/block or template demand unit) — unmet becomes open shifts.
2. **Minimize hours deviation** from contracted hours per employee (only when overtime/hours-deviation rule enabled by settings; default enabled per Q3 proposed default = weekly contracted-hours baseline).
3. **Minimize fairness spread** using configured weights/order (default proposed Q5 order: weekends, evening/night blocks, total hours, overtime hours) over the planning window.
4. **Maximize stability** vs prior published week for same team (minimize changed employee/day/template assignments); warm-start hint from prior published week + pattern.

Objective values/weights recorded in `solver_runs.params/stats`; lexicographic tiers implemented via staged optimization or weighted big-M gaps with fixed priority order (deterministic).

## Determinism & performance
- CP-SAT runs single-threaded (`num_search_workers=1`), fixed `random_seed = sha256("{solver_version}|{site_id}|{team_id}|{week_start}")` (first 8 bytes / uint64).
- Same inputs + same `solver_version` + same seed => byte-identical assignment set (stable sort by date, shift_template_id, employee_id nulls-last, source).
- Per-team-week solve: P95 <= 10 s, hard cap 30 s default (`SOLVER_TEAM_WEEK_TIME_LIMIT_S` / per-run param cap <= 60 s). On cap/feasible-not-proven, return best feasible solution found; if none, use pattern fallback.

## Pattern fallback
- If model is infeasible or no feasible solution found within cap, generate assignments from effective fixed patterns for eligible employees (respecting hard constraints 1-6/8/9; pattern itself is the candidate). Unfillable required demand becomes open shifts. Mark `stats.fallback=true`, `stats.fallback_reason`.

## Solver runs / service / job
- **solver_runs row:** status `queued|running|succeeded|failed|cancelled`; `params` includes `team_id`, `seed`, `time_limit_s`, `solver_version`, `objective_weights`, `max_consecutive_days`, `demand_source`, `idempotency_key`; `stats` includes `solve_ms`, `objective_value`, `objective_breakdown`, `shortfall_total`, `assigned_count`, `open_shift_count`, `fallback`, `fallback_reason`, `stability_pct` (when prior week exists), `fairness_spread` (per metric), `constraints_applied`, `wall_time_s`.
- **Service:** `solve_team_week(db, *, schedule_id, team_id, actor_user_id, params)` validates draft + scope, creates/runs solver core synchronously (pure domain function) and persists assignments/stats; returns solver_run + summary. Callable directly by tests and by job handler.
- **Job handler:** kind `solver.run`, payload `{schedule_id, team_id, params}`, scope_key `solver:schedule:{schedule_id}:team:{team_id}` (prevents duplicate active run). Handler checks cancel, sets progress (load/solve/persist), persists failure/cancel status. Registered via jobs registry (B04 pattern).
- **API (replaces B16 501):** `POST /api/v1/solver-runs` (Admin/Analyst, Idempotency-Key) enqueues `solver.run` (or runs inline only in tests via service) and returns 202 with solver_run/job ids; `POST /api/v1/solver-runs/{id}/cancel` requests cancel (cooperative). Read endpoints remain per B16. Audit: `solver.start`, `solver.cancel`.

## Interfaces / data
- No new tables required; uses existing `solver_runs`, `schedules`, `schedule_assignments` (B16). May add additive nullable `solver_runs.team_id` (+ index) via small migration only if needed for team-scope traceability (preferred) — migration named in impl PR; prefer no schema change.
- Settings keys (read, with defaults): `schedule.defaults` (`max_consecutive_days`, `planning_horizon_weeks`, fairness weights, solver time cap default, stability enabled), `overtime.rules` (Q3 rule; hours-deviation baseline). Missing keys fall back to documented defaults.
- Errors: 404 not found; 409 `invalid_transition` (non-draft / active run conflict via job scope unique); 422 `invalid_solver_input` (missing site/team linkage, invalid params); 501 removed for start/cancel.
- RBAC: Admin/Analyst start/cancel/read solver_runs (per §5); ESS denied.

## Acceptance criteria
1. **AC-B17-1 (hard constraints):** Solver never produces an assignment violating availability, approved time-off, required skill, one-shift/day, max-hours/week, max-consecutive-days, or fixed-pattern/locked-row rules. Fixture tests assert zero violations across representative cases (incl. partial-day time-off, overnight block, DST boundary dates, locked rows).
2. **AC-B17-2 (shortfall/open shifts):** When demand exceeds feasible capacity, result contains open-shift assignments (`employee_id=null`) for uncovered slots and `stats.shortfall_total > 0`; solver returns success (not infeasible error).
3. **AC-B17-3 (determinism):** Identical inputs + same `solver_version`/seed produce byte-identical persisted assignment sets for the team-week (same rows/fields/order after normalization). Test runs solve twice and compares canonicalized assignments + objective.
4. **AC-B17-4 (time cap/fallback):** Per-team-week solve respects configured cap (default 30 s, max 60 s). Forced-tight cap or infeasible fixture yields best-feasible-or-pattern fallback with `stats.fallback=true` and no hard-constraint violation.
5. **AC-B17-5 (solver_runs + audit):** `solver.run` job records `solver_runs` params/stats/status transitions (`queued/running/succeeded|failed|cancelled`), links schedule `solver_run_id`, and emits `solver.start` / `solver.cancel` audit events (secrets redacted, actor recorded). Cancel is cooperative and marks run/job cancelled.
6. **AC-B17-6 (service/API wiring):** `solve_team_week` service is invokable by B04 job handler and by tests without HTTP; `POST /api/v1/solver-runs` returns 202 for Admin/Analyst and enqueues `solver.run` (idempotent by Idempotency-Key/scope); Analyst/Admin can read; ESS denied (403/404 per matrix).
7. **AC-B17-7 (pattern fallback correctness):** Pattern fallback uses effective pattern assignments for date/team employees and emits only hard-constraint-safe assignments plus open shifts for residual demand; flagged in stats.

## Test plan
- `backend/libreschedule/tests/unit/test_solver_determinism.py` — seed derivation, canonical assignment equality, same inputs => identical result.
- `backend/libreschedule/tests/unit/test_solver_constraints.py` — pure/model-level fixtures for each hard constraint + shortfall/open-shift objective.
- `backend/libreschedule/tests/integration/test_solver_core.py` — service persists assignments/solver_runs, locked-row preservation, fallback flag, cancel/failure status.
- `backend/libreschedule/tests/integration/test_solver_api.py` — POST /solver-runs 202 enqueue + RBAC (Admin/Analyst allow, ESS deny), cancel, read; Idempotency-Key.
- `backend/libreschedule/tests/integration/test_solver_job.py` — `solver.run` handler registered, scope conflict, cancel/progress.
- `backend/libreschedule/tests/perf/test_perf_solver.py` — per-team-week P95 <= 10 s, hard cap 30 s on synthetic fixture (reference hardware/CI budget); marked perf.
- Commands (validator): `cd backend && uv run pytest -q tests/unit/test_solver_determinism.py tests/unit/test_solver_constraints.py tests/integration/test_solver_core.py tests/integration/test_solver_api.py tests/integration/test_solver_job.py` (+ perf marker separately); `make api-check`; `alembic upgrade head` on empty DB (if migration added); schema/payroll guards per CI.

## Non-goals
- No site-week fanout/orchestration, parallel team decomposition, warm-start across runs beyond prior-week hint input (B18).
- No schedule editor UI changes (B19) or swap/approval flows (B22/B23).
- No new forecast/demand generation; consumes existing demand data.
- No automatic publish; solver writes draft assignments only.
- No payroll/money concepts.

## Risk tier
**2 (normal).** Adds solver execution path and writes draft assignments/solver_run records; reversible by discarding draft / rerun. No destructive migration beyond optional additive nullable column.

## Rollback
Revert B17 PR; remove `solver.run` handler registration; leave `solver_runs` rows as historical. If additive column migration added, follow forward-only policy (roll forward) — prefer no schema change in B17.

## Owner decisions (resolved 2026-12-30)
1. **Q3 (resolved):** Overtime = hours above contracted weekly hours (configurable, hours only). Use contracted weekly hours as the baseline for the hours-deviation soft objective when present; if missing, skip that term.
2. **Q5 (resolved):** Fairness priority order = weekends, evening/night, total hours, overtime (weighted) per plan defaults.

## Open decisions
- None.