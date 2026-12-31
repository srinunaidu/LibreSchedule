# Feature: B15 — Forecast engine + forecast UI

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)**  
**Fulfills:** build-plan B15 (F#12); foundation F#12/AC-14, AD-14, §4 (`forecast_runs`, `forecasts`, `forecast_overrides`, `forecast_evaluations`, `forecast_method`), §9 (audit/CSRF/rate limits).  
**Depends on:** B04 (jobs/worker/progress/cancel), B07 (holidays/settings, `forecast.defaults`), B14 (demand_history + demand grid/series grain).

## Owner decisions (2026-12-30)
1. **All-sites run shape:** one B04 job `forecast.run` that chunks sites sequentially with per-site/series progress (single job id). No parent+child jobs.
2. **Horizon bounds:** default 4 weeks (from `forecast.defaults`), min 1 week, max 12 weeks. API/UI enforce bounds.

## Behavior
Admin/Analyst can run a deterministic demand forecast per site (or all sites) over a selected horizon, review forecast vs actual demand with uncertainty, inspect backtest accuracy, and apply per-cell overrides that survive recompute. Forecast runs execute as B04 background jobs with progress/cancel. ESS has no access.

## Acceptance criteria
1. **AC-B15-1 (migration/model):** Migration `0013_forecasting` (or next after B14 head) creates `forecast_runs`, `forecasts`, `forecast_overrides`, `forecast_evaluations` per foundation §4 (fields, FKs, checks, unique/indexes, `forecast_method` enum values used). `alembic upgrade head` from empty DB succeeds; schema guard still passes (no payroll columns).
2. **AC-B15-2 (engine deterministic):** `POST /api/v1/forecasts/runs` enqueues a B04 job (`kind=forecast.run`, scope `forecast:site:{site_id}` or `forecast:all`) that computes daily rows per series `(team_id, job_role_id, shift_block_id, date)` for `horizon_start..horizon_end` using numpy day-of-week factors (robust median of last 8 same weekdays) + damped linear trend on weekly means; sparse series fall back to moving average. Output is non-negative integer `required_headcount` plus `p10`/`p90` (80% interval from residual quantiles). Identical inputs + params produce byte-identical forecast rows and stats.
3. **AC-B15-3 (backtest/accuracy):** Each run stores backtest evaluation on the last 28 available demand-history days (per series where actuals exist) in `forecast_evaluations` and aggregates run-level `mae`, `wmape`, `bias` on `forecast_runs`; method/params recorded in `params` jsonb. Accuracy panel API returns these metrics and per-series eval rows (paginated/filtered).
4. **AC-B15-4 (overrides survive recompute):** `POST/PUT/DELETE /api/v1/forecast-overrides` (and list/get) upsert/delete by unique `(team, job_role, shift_block, date)` with reason/audit. A recompute creates a new `forecast_runs`/`forecasts` result but never modifies or deletes existing `forecast_overrides`; effective forecast reads return override value when present (marked `source=override`/`method=override`) alongside model value.
5. **AC-B15-5 (jobs/progress/cancel):** Forecast run executes as a B04 job with progress pct/message (chunked by site/series), heartbeat, cooperative cancel within 15s, and status readable via `GET /api/v1/jobs/{id}`. Cancel leaves run marked `cancelled` with no partial-row corruption (transactional per chunk/write).
6. **AC-B15-6 (RBAC/CSRF/audit):** Endpoints enforce foundation matrix: Admin/Analyst `R + run` for forecast runs/forecasts/evaluations and `CRU+delete` for overrides; ESS denied (403). Mutating routes require CSRF and `Idempotency-Key` on run creation. Audit events emitted: `forecast.run`, `forecast.override.create`, `forecast.override.update`, `forecast.override.delete` with actor/resource/before/after (no secrets).
7. **AC-B15-7 (UI):** Forecast screen (AN-03) provides: run dialog (site or all sites, horizon weeks, method note), run history, forecast-vs-demand chart with p10–p90 band, accuracy panel (MAE/WMAPE/bias), override editor (cell edit with reason, remove), and progress/cancel state. UI shows "moving-average fallback" for sparse series and badges overridden cells; uses generated TS client only; handles loading/empty/error/forbidden states.
8. **AC-B15-8 (perf):** On 10k synthetic dataset (≈7,500 series, 4-week horizon + 28-day backtest), a full run completes ≤ 5 min on reference hardware profile; API list/detail p95 < 300 ms (paginated, max 100).

## Non-goals
- No external ML service, no AutoML, no paid/cloud forecasting APIs.
- No automatic schedule generation or demand mutation from forecast (B16+ consume forecasts).
- No payroll/monetary/cost fields.
- No ESS visibility or per-employee forecast.
- No attendance-based actuals (post-MVP); backtest uses `demand_history` actuals only.
- No email/push notifications for run completion (in-app job status only).

## Interfaces / data
- **Migration:** `0013_forecasting` creates `forecast_runs`, `forecasts`, `forecast_overrides`, `forecast_evaluations` (+ supporting indexes/constraints) per foundation §4; no existing-table mutation.
- **APIs (`/api/v1`, OpenAPI + `x-permission`):** `POST /forecasts/runs` (run), `GET /forecasts/runs`, `GET /forecasts/runs/{id}`, `POST /forecasts/runs/{id}/cancel`, `GET /forecasts` (filter site/team/role/block/date/run, paginated), `GET /forecasts/evaluations` (filter run/site/series/date, paginated), `GET /forecast-overrides`, `POST /forecast-overrides`, `PATCH /forecast-overrides/{id}`, `DELETE /forecast-overrides/{id}`. Read endpoints return effective value + override marker.
- **Jobs (B04):** `forecast.run` (idempotency key per run request; scope prevents duplicate active run for same scope). Handler chunks by site/series, heartbeats, checks `cancel_requested`.
- **Engine:** numpy-based deterministic computation (fixed ordering, no nondeterministic parallel reduction affecting results); params include horizon, method, seed/version; `solver_version`-analog `engine_version` recorded.
- **Settings:** reads `forecast.defaults` (horizon/method defaults) from B07 settings; run request may override within allowed bounds.
- **UI:** `frontend` Forecast screen (AN-03) route/nav entry for Admin/Analyst; components for run dialog, history table, chart (line + p10–p90 band), accuracy panel, override grid/editor.
- **Audit:** `forecast.run`, `forecast.override.create`, `forecast.override.update`, `forecast.override.delete`.

## Test plan
- `alembic upgrade head` on empty DB (migration smoke) + schema/payroll guard green.
- `backend/tests/unit/test_forecast_engine.py`: day-of-week median + damped trend math, sparse-series moving-average fallback, non-negative int output, p10/p90 ordering, deterministic byte-identical output for same fixture inputs.
- `backend/tests/integration/test_forecast_runs.py`: run job creates run/forecast rows per series/day, progress/cancel, cancelled status, idempotency/scope guard.
- `backend/tests/integration/test_forecast_overrides.py`: override CRUD, unique-key upsert, recompute preserves overrides, effective read marks override.
- `backend/tests/integration/test_forecast_accuracy.py`: 28-day backtest rows written; MAE/WMAPE/bias computed and stored.
- `backend/tests/integration/test_forecast_rbac_audit.py`: Admin/Analyst allowed, ESS 403; CSRF on mutating routes; audit events emitted with before/after.
- `backend/tests/perf/test_forecast_perf.py` (perf-marked): 10k synthetic dataset, 4-week horizon + backtest completes ≤ 5 min.
- Frontend: component/E2E smoke for AN-03 (run dialog, chart renders, override edit, progress/cancel, empty/error/forbidden states).
- `make api-check`, lint/type/test CI green.

## Risk tier
**2 (normal).** New additive tables and a background compute job; reads demand history but does not mutate demand/schedules. Cancel/transaction boundaries prevent partial corruption; no auth/crypto/deployment changes.

## Rollback
Revert PR and redeploy prior image; restore DB from pre-deploy backup if migration was applied (forward-only migration). Forecast tables are isolated (B16+ not yet consuming in this slice except read-only future contract); no existing-table data mutation to undo.

## Open decisions
None (resolved by owner decisions 2026-12-30 above).
