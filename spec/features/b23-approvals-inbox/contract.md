# Feature: B23 — Analyst approvals inbox + open shifts management

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B23 (NEW) · Depends: B09, B21, B22 · Wave 15  
**UX ref:** `docs/plan/04-ux-ui.md` AN-07 Approvals inbox, AN-08 Open shifts  
**Foundation/related:** `spec/features/foundation/contract.md` §5 RBAC (time_off_requests, swap_requests, schedules/schedule_assignments), §9 (auth/CSRF/rate limits/problem+json/audit/Idempotency-Key/notifications); `spec/features/b09-time-off/contract.md`; `spec/features/b16-schedule-store/contract.md` (change-request routing per Q6, draft/new-version immutability); `spec/features/b21-ess-portal/contract.md` (notifications hook); `spec/features/b22-swaps-giveaways/contract.md` (swap/giveaway/claim decide APIs).

## Owner decisions (2026-12-30)
1. **Change-request ownership:** B16 owns `schedule_change_requests` (entity + state machine). B23 consumes it (list/approve/decline UI+API) — no new entity.
2. **Open-shift discard semantics:** Open-shift discard = draft-only hard-delete of the open assignment (audited). Published schedules are read-only; to remove an open shift from a published context use B16 new-version flow.

## Behavior
Provides one Admin/Analyst inbox for pending decisions across time-off requests, swap/giveaway requests, open-shift claims, and availability/schedule change requests (Q6). The inbox supports type/status filters, approve/deny with reason, and bulk time-off decisions; each decision uses the owning domain's state machine/API semantics (no published-schedule mutation except via B16/B22-approved draft-version flow). Provides open-shifts management for a selected site/week: view open/unfilled slots (shortfall and giveaway/open-pool), assign an eligible associate into a draft, discard an eligible draft open slot, and make an open slot visible to ESS as open pool. All decisions/management actions emit audit events and requester/affected-party notifications.

## Acceptance criteria
1. **AC-B23-1 (unified inbox API):** `GET /api/v1/approvals/inbox` (Admin/Analyst) returns paginated items with `item_type` (`time_off|swap|giveaway|open_shift_claim|availability_change`), `id`, `status`, `site_id/team_id`, requester summary (display name, employee id), date/shift summary, age/submitted_at, and a `constraint_check` summary object when applicable (pass/fail/details ref). Filters: `type`, `status` (default `pending`/`pending_approval` as applicable), `site_id`, `team_id`, `from`, `to`. Response contains no secrets/PII beyond minimal display fields; cross-scope data follows RBAC/no-leak rules.
2. **AC-B23-2 (decision routing):** `POST /api/v1/approvals/inbox/{item_type}/{id}/approve` and `/decline` require `decision_note` on decline (optional on approve) and delegate to the owning domain transition (B09 time-off approve/decline; B22 swap/giveaway/claim approve/decline; B16/B23 availability-change approve/decline). Invalid type/id/state returns 404/409 problem+json (`invalid_transition`/domain code). Decisions are idempotent when the same final state is already applied (safe no-op 200 with current state) and never double-apply side effects.
3. **AC-B23-3 (bulk time-off decisions):** `POST /api/v1/approvals/inbox/time-off/bulk` accepts `{action: approve|decline, ids:[], decision_note?}` (decline requires note), processes each id independently in its own transaction, returns per-item results `{id,status,ok,code?}` plus summary counts. Max batch size enforced (default 100) with 422/400 on overflow. No partial-row corruption; already-decided/conflicting rows reported as failed items, not fatal to the batch.
4. **AC-B23-4 (availability/schedule change requests):** Inbox includes availability-change requests created when ESS edits availability/time-off-adjacent data touching a published shift per Q6/B16 routing. The inbox item exposes requested change summary and affected published shift refs. Approve applies the routed change per B16 contract and records decision metadata; decline records reason and leaves published schedule unchanged. If B16 change-request endpoints are present, inbox delegates; B23 does not define a conflicting parallel state machine.
5. **AC-B23-5 (open shifts management API):** `GET /api/v1/open-shifts` (Admin/Analyst) lists open slots for `site_id`+`week_start` (required) with filters `team_id`, `role_id`, `shift_block_id`, `source` (`shortfall|giveaway|open_pool`), `date`. Item includes assignment/schedule ids, date, team/role/block, required vs assigned counts context, source, publish status, and eligibility hint metadata. `POST /api/v1/open-shifts/{assignment_id}/assign` assigns an eligible employee into a draft assignment (or draft version created via B16 new-version flow when source is published context) after hard-constraint check; `POST /api/v1/open-shifts/{assignment_id}/discard` removes an eligible draft open slot; `POST /api/v1/open-shifts/{assignment_id}/make-open-pool` marks eligible slot visible to ESS open-shift pool. All actions validate site/week scope and never mutate published rows.
6. **AC-B23-6 (notifications):** Every approve/decline (single or bulk item) emits B21 notification(s) to the requester and affected parties defined by the owning domain (time-off owner; swap requester/target/claimant; change-request requester; Analyst/Admin scope where already defined). Payload includes `kind`, item type/id, decision, reason when present, and deep link. Notification failure does not roll back the domain decision.
7. **AC-B23-7 (RBAC/CSRF/audit/OpenAPI):** All inbox/open-shift management endpoints require Admin or Analyst; ESS has no access (403/no-leak as applicable). All mutations require CSRF; single-item approve/decline and bulk accept `Idempotency-Key`. Audit events emitted in the same transaction as each decision/action: `approval.approve|approval.decline|approval.bulk_decide`, plus domain-native events (`time_off.*`, `swap.*`) and `open_shift.assign|open_shift.discard|open_shift.make_open_pool`. OpenAPI declares `x-permission`, request/response schemas, and problem+json codes; generated TS client used by SPA.
8. **AC-B23-8 (frontend):** Admin/Analyst "Approvals inbox" (AN-07) shows tabs Time-off, Swaps & giveaways, Availability changes, Open-shift claims with type/status filters, row details (requester, dates, details, constraint-check result, age), approve/deny with reason, bulk time-off approve/deny, empty/loading/error/403 states, and optimistic update with rollback on error. "Open shifts" (AN-08) shows filterable table (date/team/role/block/required vs assigned/source), assign drawer with eligible associates, make-open-pool, discard; past-date rows read-only. Keyboard/focus/labels follow UI rules.
9. **AC-B23-9 (guards):** `make api-check` clean. No payroll/money fields. No new PII in logs. Schema/migration guard passes (additive migration only if needed for inbox indexes/materialized helpers).

## Non-goals
- No new swap/time-off state machines (reuse B09/B22/B16 domain rules).
- No auto-approval, no email/SMS/push, no solver re-optimization run.
- No direct published-schedule mutation; no cross-site assignment.
- No manager role, no custom approval workflows/escalation chains.
- No attendance/payroll/cost reporting.

## Interfaces / data
- **APIs (`/api/v1`):**
  - `GET /approvals/inbox` — unified read model (Admin/Analyst).
  - `POST /approvals/inbox/{item_type}/{id}/approve` — `{decision_note?}`.
  - `POST /approvals/inbox/{item_type}/{id}/decline` — `{decision_note}` required.
  - `POST /approvals/inbox/time-off/bulk` — `{action, ids[], decision_note?}`.
  - `GET /open-shifts` — site/week scoped list.
  - `POST /open-shifts/{assignment_id}/assign` — `{employee_id}` (draft-targeted).
  - `POST /open-shifts/{assignment_id}/discard`.
  - `POST /open-shifts/{assignment_id}/make-open-pool`.
- **Data:** Reuses `time_off_requests`, `swap_requests`, `schedules`, `schedule_assignments`, `notifications`, `audit_log`. Availability-change requests reuse the B16-routed request entity/endpoint contract (Q6, plan 7.5); B23 adds only additive read-model indexes/views if required (no duplicate source of truth).
- **Domain delegation:** Time-off decisions call B09 service/transition; swap/giveaway/claim decisions call B22 service/transition; availability-change decisions call B16/B23-approved change-request service.
- **Security:** Session auth + RBAC matrix entries for `approvals` and `open_shifts` (Admin/Analyst full; ESS none). CSRF on mutations, standard rate limits, Idempotency-Key on decisions. Audit in same transaction; problem+json stable codes (`invalid_transition`, `time_off_overlap`, `swap_constraint_violation`, `open_shift_not_assignable`, `bulk_limit_exceeded`).

## Test plan
- `pytest backend/tests/integration/test_approvals_inbox_api.py` — AC-B23-1/2/4 (unified listing, filters, decision routing, idempotent decisions, availability-change item shape).
- `pytest backend/tests/integration/test_approvals_bulk_time_off.py` — AC-B23-3 (per-item outcomes, batch limit, no fatal batch on single conflict, audit/notification per decided item).
- `pytest backend/tests/integration/test_open_shifts_management.py` — AC-B23-5 (list sources/filters, assign creates draft-only change, discard draft slot, make-open-pool visibility, published immutability).
- `pytest backend/tests/integration/test_approvals_notifications.py` — AC-B23-6 (notify calls/payloads for approve/decline/bulk; notification failure no-op).
- `pytest backend/tests/integration/test_approvals_rbac_audit.py` — AC-B23-7 (Admin/Analyst allow, ESS denied, CSRF, Idempotency-Key, audit events, OpenAPI x-permission).
- `pnpm -C frontend test --run src/features/approvals` — AC-B23-8 inbox tabs/filter/actions/bulk/optimistic rollback/error states.
- `pnpm -C frontend test --run src/features/openShifts` — AC-B23-8 open-shifts table/assign drawer/discard/make-open-pool/past-date read-only.
- `make api-check` / CI green (ruff, mypy, pytest, vitest, openapi diff, schema guard) — AC-B23-9.

## Risk tier
**Tier 2 (normal).** Additive read-model/API/UI over existing decision domains; main risk is inconsistent cross-domain decision side effects or accidental published-schedule mutation. Mitigated by delegating to existing domain transitions, transaction-per-item bulk handling, and immutability/RBAC/audit tests.

## Rollback
Revert PR and redeploy prior image. Any additive indexes/views are forward-only and harmless; no data-shape rollback required. Disable inbox/open-shift routes via revert; underlying B09/B22/B16 domain data remains valid.

## Open decisions
- None (resolved 2026-12-30; see Owner decisions above).