# Feature: B12 — Import engine + wizard UI

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)**
**Fulfills:** build-plan B12 (F#7); foundation F#7/AC-10, AD-11/AD-12, §3 (file storage), §4 (`import_batches`, `import_rows`, `import_status`, `import_type`), §8 (import contract), §9 (audit/CSRF/rate limits).
**Depends on:** B01 (scaffold/migrations), B02 (auth/RBAC/audit), B03 (web shell/Admin UI patterns), B04 (jobs/worker/progress/cancel).

## Owner decisions (2026-12-30)
1. **Template scope in B12:** Ship downloadable templates (static header definitions) for all 16 foundation `import_type`s in B12. Parsing/commit adapters land in B13 (B12 commit validates structure + stages rows; type-specific apply is pluggable and can be a no-op/"not yet supported" for types without an adapter, clearly reported). Engine rejects commit for types without a registered adapter.
2. **Error CSV download audit:** Audit original-file and error-CSV downloads as `import.download` (audit events carry actor/resource/before/after; no file contents/secrets).

## Behavior
Admin/Analyst can import supported workforce data files through a 7-stage wizard: Upload → Type select → Column map → Validate → Dry-run → Commit → Summary. Files (CSV/XLSX, ≤50 MB) are stored by SHA-256 and processed by B04 jobs (validate/dry-run/commit) with progress/cancel. Validation writes staged `import_rows` with stable row/column error codes; dry-run previews create/update/skip/error counts and sample diffs without mutating target tables. Commit is atomic by default; optional "Commit valid rows only" (`allow_partial`) commits valid rows and skips errors (recorded in batch options/audit). Summary shows counts and offers an error CSV (`row_number,column,code,message`) and original-file download. Saved column mappings per import type speed re-imports. Raw uploads are purged 30 days after batch completion.

## Acceptance criteria
1. **AC-B12-1 (migration/model):** Migration `0011_imports` (next after `0010_time_off`) creates `import_batches` and `import_rows` per foundation §4 (fields, enums/checks, indexes, `import_status` lifecycle, partial unique `(type,sha256)` where `status='committing'`, `ON DELETE CASCADE` rows). `alembic upgrade head` from empty DB succeeds.
2. **AC-B12-2 (upload/storage):** `POST /api/v1/imports/uploads` accepts `.csv`/`.xlsx` ≤50 MB (413 above), stores file at `<LIBRESCHEDULE_DATA_DIR>/uploads/<sha256-prefix>/<sha256>.<ext>`, records batch (`uploaded`, filename, sha256, size). CSV parsed streaming UTF-8 (BOM tolerated); XLSX read-only first sheet, single header row. Malformed/empty/missing-header files return RFC 7807 errors. Re-upload of identical `(type,sha256)` for a previously committed batch warns "already imported at <time>" and requires explicit confirmation.
3. **AC-B12-3 (mapping/validate):** User selects `import_type` and maps columns (auto-suggest by normalized header name); mapping saved per type in `settings.import_mappings.<type>`. `POST /imports/{id}/validate` enqueues a B04 job (`kind=import.validate`, scope `import:{id}`) that parses, stages rows into `import_rows` (raw/normalized/status/action/errors), and computes counts/warnings. Unknown columns warn+ignore; empty rows skipped; required-header mapping completeness enforced.
4. **AC-B12-4 (dry-run):** `POST /imports/{id}/dry-run` enqueues `import.dry_run`; produces preview (create/update/skip/error counts, first 50 diffs) with no target-table writes. Dry-run is blocked when batch is not validated; re-validate clears stale staged preview.
5. **AC-B12-5 (commit atomicity/partial):** `POST /imports/{id}/commit` requires explicit confirmation + CSRF + `Idempotency-Key`; re-verifies file sha256; enqueues `import.commit`. Default atomic: any row error or injected mid-commit failure rolls back all target changes and marks batch `failed` with safe error. `allow_partial=true` (explicit, audited, stored in `options`) commits only valid rows and marks error rows skipped; commit records per-row `committed|skipped` and batch result summary. Re-committing same committed batch is a no-op.
6. **AC-B12-6 (errors/templates):** `GET /imports/{id}/rows?status=error` returns row errors; `GET /imports/{id}/errors.csv` downloads `row_number,column,code,message`. `GET /imports/templates/{type}?format=csv|xlsx` downloads a template for each supported `import_type` (header row matches foundation §8); template round-trip through validate yields zero errors on empty/valid sample.
7. **AC-B12-7 (jobs/progress/retention):** Validate/dry-run/commit run as B04 jobs with progress pct/message, cooperative cancel (≤15s), and readable status via `/jobs/{id}`. A `import.purge_uploads` scheduled job deletes raw upload files for batches completed > `UPLOAD_RETENTION_DAYS` (default 30) while retaining batch/row metadata and audit.
8. **AC-B12-8 (RBAC/UI):** `/api/v1/imports*` endpoints enforce foundation matrix: Admin full for all types; Analyst full for workforce types and denied `users` type (`import.users` Admin-only, server-side). ESS 403. Routes declare `x-permission`; mutating routes require CSRF; audit events `import.upload|validate|dry_run|commit|cancel|download` carry actor/resource/before/after (no file contents/secrets). ADM-14 Import center lists batches (filter type/status, resume, download error CSV/original). ADM-15 wizard implements the 7 stages with progress, row-error table, and explicit partial-commit checkbox.
9. **AC-B12-9 (perf):** On 10k-row employee CSV (synthetic), validate completes ≤60 s and atomic commit completes ≤120 s on reference hardware profile (CI perf-marked test, reproducible seed).

## Non-goals
- No B13 adapter business logic for all 16 types beyond the engine contract/registry hook and templates (B13 delivers adapters, dependency order, dedupe/upsert rules, provisioning).
- No payroll/rate/tax columns (rejected `payroll_columns_not_supported` per foundation).
- No HRIS/connectors, no email notifications, no background auto-import.
- No in-place file editing; no delete of committed target data except adapter-defined `deactivate_missing` handled in B13.
- No XLSX multi-sheet/multi-header support.

## Interfaces / data
- **Migration:** `0011_imports` adds `import_batches`, `import_rows`, enums/checks/indexes per foundation §4; no existing-table mutation except additive FKs.
- **Storage:** `LIBRESCHEDULE_DATA_DIR/uploads/<sha256-prefix>/<sha256>.<ext>`; max `UPLOAD_MAX_MB` (50); raw retention `UPLOAD_RETENTION_DAYS` (30) then purge job.
- **APIs (`/api/v1`, OpenAPI + `x-permission`):** `POST /imports/uploads`, `GET /imports`, `GET /imports/{id}`, `POST /imports/{id}/type`, `POST /imports/{id}/mapping`, `POST /imports/{id}/validate`, `POST /imports/{id}/dry-run`, `POST /imports/{id}/commit`, `POST /imports/{id}/cancel`, `GET /imports/{id}/rows`, `GET /imports/{id}/errors.csv`, `GET /imports/{id}/file`, `GET /imports/templates/{type}`.
- **Jobs (B04):** `import.validate`, `import.dry_run`, `import.commit` (scope `import:{batch_id}`, idempotent per active scope), `import.purge_uploads` (scheduled). Handlers cooperative-cancel and heartbeat.
- **Settings:** `import_mappings` jsonb keyed by `import_type`.
- **Audit:** `import.upload`, `import.validate`, `import.dry_run`, `import.commit`, `import.cancel`, `import.download` (error/original/template downloads as read-audit where required by policy; minimum mutating + file-download events).
- **UI:** ADM-14 Import center, ADM-15 Import wizard (stepper, mapping UI, row-error table, progress/cancel, partial-commit checkbox, template download). Uses generated TS client only.

## Test plan
- `backend/tests/integration/test_migrations.py`: `0011_imports` creates tables/indexes/constraints.
- `backend/tests/integration/test_import_upload.py`: CSV/XLSX upload, BOM CSV, 50MB 413, sha256 storage, malformed file 4xx, duplicate committed-file warning.
- `backend/tests/integration/test_import_pipeline.py`: validate stages rows/errors; dry-run no target writes; atomic commit rollback on injected failure; partial commit commits valid rows only; re-commit no-op; idempotency-key honored.
- `backend/tests/integration/test_import_templates.py`: every template downloads (csv/xlsx), headers match §8, round-trip validate clean.
- `backend/tests/integration/test_import_rbac.py`: Admin/Analyst/ESS matrix; Analyst denied `users` type; CSRF on mutating routes; audit events emitted.
- `backend/tests/integration/test_import_jobs.py`: validate/dry-run/commit as B04 jobs, progress visible, cancel within bound, purge job removes only expired raw files.
- `backend/tests/perf/test_import_perf.py` (perf-marked): 10k-row CSV validate ≤60s, commit ≤120s (synthetic seed).
- Frontend: `frontend` component/E2E smoke for ADM-14/15 wizard states (loading/empty/error/forbidden), mapping, error table, progress/cancel.
- `make api-check` (OpenAPI drift); `make lint`/type/test CI green.

## Risk tier
**2 (normal).** New tables and file-handling path; commit mutates target data but is atomic by default with rollback on failure and audited. No auth/crypto changes.

## Rollback
Revert PR and redeploy prior image; run forward-only DB rollback via restore-from-backup taken before deploy (additive migration). Disable `import.purge_uploads` schedule; existing uploads/batches remain inert. No existing-table data mutation to undo beyond any committed import batches (operator restores backup if needed).

## Open decisions
1. **Template scope in B12:** ship downloadable templates (static header definitions) for all 16 foundation `import_type`s in B12, while B13 registers commit adapters/handlers per type — confirm (avoids template churn later; engine rejects commit for types without registered adapter).
2. **Error CSV download audit:** treat error/original file downloads as `import.download` audit events (like backup downloads) or as read-only access-log only — confirm preferred level (contract proposes auditing original-file and error CSV downloads).
