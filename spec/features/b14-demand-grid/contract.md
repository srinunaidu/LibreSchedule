# Feature: B14 — Demand history + demand grid

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced).**

Depends on: B05 (org config: teams/job_roles/shift_blocks), B07 (holidays), B12 (import engine), B13 (adapters). Foundation refs: F#11, AC-13, §4 `demand_history`, §5 RBAC, §8 import type `demand_history`, AD-12/13/18.

## Owner decisions (recorded)
1. Migration number is `0012_demand_history` (next after 0011).
2. Bulk copy week is same-site/team + single target ISO-week picker only (no multi-week range) for v1.

## Behavior
- Admin (import restricted to Admin) records daily staffing demand per `(team, job_role, shift_block, date)` (0–1000 headcount) via manual entry, bulk upsert, or file import (CSV/XLSX through B12 wizard).
- Analyst/Admin use Demand grid (AN-02) to view/edit an ISO-week by site/team context with holiday overlay, inline edit, bulk fill/copy, and clear; unsaved-change indicator.
- System enforces grain uniqueness, bounds, and site-consistency; re-import/upsert of identical rows is idempotent (no duplicates, reports skip/no-op).
- A scheduled retention job purges `demand_history` rows older than 3 years.

## Acceptance criteria
1. **AC-B14-1 (migration):** Forward-only Alembic migration `0012_demand_history` (next after `0011_imports`; renumber if conflict) creates `demand_history`: `id` bigint identity pk, `team_id` FK teams, `job_role_id` FK job_roles, `shift_block_id` FK shift_blocks, `date` date not null, `required_headcount` int not null, `source` text/check (`manual|import`) not null, `updated_by` FK users null, `updated_at` timestamptz not null default now(); unique `(team_id, job_role_id, shift_block_id, date)`; check `required_headcount >= 0 and required_headcount <= 1000`; indexes `(date)`, `(team_id, date)`. `alembic upgrade head` on empty DB passes; schema/payroll guard green.
2. **AC-B14-2 (grain validation):** Create/upsert/import rejects unknown team/role/block, team/block site mismatch (stable code e.g. `site_mismatch`), headcount outside 0–1000, bad date/shape, and duplicate grain in same payload/file with row-level errors; no partial silent corruption.
3. **AC-B14-3 (manual/bulk upsert API):** Authenticated Admin/Analyst endpoints support list (filter site/team/role/block/date range, paginated ≤100), single upsert, and bulk upsert (atomic transaction) keyed by natural grain; same input re-applied yields no duplicate rows and stable result (`created/updated/skipped` counts). Mutations require CSRF, emit audit events (`demand_history.create|update|bulk_upsert|delete` as applicable) with actor/request/resource/before-after (no secrets), and enforce RBAC (ESS 403).
4. **AC-B14-4 (import adapter):** B12 import wizard accepts `demand_history` (CSV/XLSX) using foundation template (`date*,team_code*,role_code*,block_code*,required_headcount*`); replaces `_UnsupportedAdapter` placeholder. Validate/dry-run/commit behave per B12 (row errors, dedupe/idempotent re-import = skips/no-op, no duplicate rows on identical re-commit). Existing 14 adapters unaffected.
5. **AC-B14-5 (grid UI AN-02):** Demand grid shows ISO-week team×role×shift_block×date cells filtered by site/team; inline numeric edit (0–1000); holiday column overlay from B07 holidays (tinted/labelled, read-only overlay not a demand row); bulk fill/copy/clear actions; unsaved-change indicator; virtualised/paginated rendering safe for 10k-scale data. Keyboard-accessible edit path; loading/empty/error/403 states.
6. **AC-B14-6 (retention):** `demand.purge_history` job (idempotent, audited/observable via jobs) deletes `demand_history` rows with `date < (current_site_local/UTC policy date - 3 years)` in batches; re-run is safe. Job registered/schedulable per B04 ops pattern; dry-run/count mode for admin visibility.
7. **AC-B14-7 (security/regression):** No payroll columns/fields; problem+json errors; OpenAPI `x-permission` declares demand_history routes; ESS cannot read/mutate demand; audit log append-only invariants hold.

## Non-goals
- Forecast computation/overrides UI (B15). Solver/schedule consumption beyond readable data (B16+).
- New demand grains (no site-only/weekly/monthly rows), no monetary/cost fields, no external data sync.
- Holiday CRUD (B07) or import engine/wizard framework changes (B12) except registering the real adapter.
- Attendance import (post-MVP).

## Interfaces / data
- **Migration:** `backend/migrations/versions/0012_demand_history.py`.
- **Model/service:** `demand_history` ORM model; service validates grain/FKs/site match/bounds; bulk upsert uses `INSERT ... ON CONFLICT (team_id, job_role_id, shift_block_id, date) DO UPDATE` (or equivalent) within transaction.
- **API (OpenAPI `/api/v1`):** `GET /demand` (list/filter), `PUT /demand` or `POST /demand/bulk-upsert` (bulk), `PATCH/PUT /demand/{id}` or grain-key upsert for inline edit, `DELETE /demand/{id}` (Admin/Analyst; optional but supports clear). Exact shapes follow existing pagination/problem+json conventions; all declare `x-permission: demand_history:*`.
- **Import:** register real `demand_history` adapter in `backend/libreschedule/services/imports.py` (replace `_UnsupportedAdapter`); template/mapping already present.
- **UI:** `frontend` Demand grid page (AN-02) wired to API; holiday overlay reads B07 holidays endpoint.
- **Jobs:** `demand.purge_history` handler in jobs registry; retention window 3 years.
- **Compat:** additive; no existing table mutation; import_type enum already contains `demand_history`.

## Test plan
- `uv run pytest backend/tests/test_migrations.py -q` (0012 applies).
- `uv run pytest backend/tests/unit -q -k demand` (grain validation, bounds, site-mismatch, idempotent upsert normalization).
- `uv run pytest backend/tests/integration -q -k demand` (AC-B14-2/3: CRUD/bulk upsert idempotent, RBAC/CSRF/audit, pagination caps, 409/422 codes).
- `uv run pytest backend/tests/integration -q -k import` (AC-B14-4: demand_history dry-run/commit, re-import no-op/no-dup, error CSV codes; existing adapter regression).
- `uv run pytest backend/tests/integration -q -k jobs` (AC-B14-6: purge deletes only >3y rows, idempotent).
- `make api-check` (OpenAPI + `x-permission`).
- Frontend: `pnpm -C frontend test --run` (grid render/edit/bulk-fill/copy, holiday overlay, bounds/error states).
- Manual/UAT: AN-02 grid edit + bulk copy across week, holiday overlay visible, import demand_history CSV round-trip.

## Risk tier
**2 (normal).** Additive migration + new endpoints/UI/job; data-correctable; no auth/crypto/deploy change. Retention deletes old rows only (bounded by 3-year policy).

## Rollback
Revert PR and redeploy prior image. Migration 0012 is additive (new table); if applied, roll forward with corrective migration only (no downgrade) and/or restore pre-deploy backup per B27 procedure. Disable/unschedule `demand.purge_history` job; committed demand rows are normal auditable data.

## Open decisions
1. **Migration number:** use `0012_demand_history` (next after `0011_imports`) unless a concurrent slice claims 0012; confirm before merge.
2. **Bulk copy UX target:** AN-02 states “copy week” with target-week confirmation — confirm copy is limited to same site/team filter and a single target ISO-week picker (no multi-week range) for v1.
