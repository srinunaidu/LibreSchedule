# Feature: B22 — Swaps & giveaways + open shifts

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B22 (F#16 part) · Depends: B16, B17, B21  
**Foundation refs:** `spec/features/foundation/contract.md` §4 (`swap_requests`, `schedules`, `schedule_assignments`), §5 RBAC (`swap_requests`, schedules/assignments), §9 (auth/CSRF/rate limits/problem+json/audit/Idempotency-Key), AD-16, AC-15, AC-18, Q1 (Analyst/Admin approves swaps; no auto-approve default).  
**Related:** `spec/features/b16-schedule-store/contract.md` (lifecycle/new-version/published immutability), `spec/features/b21-ess-portal/contract.md` (ESS shell, notifications service/hook contract).

## Owner decisions (2026-12-30)
1. **Giveaway/open-shift claim target:** On giveaway/open-shift claim, record the claimant as `target_employee_id` at accept time (audit/notification clarity) while keeping `target_assignment_id` null. Kind remains `giveaway`/claim as modeled (no new enum value).
2. **Open-shift claim approval path:** Published open-shift claims require Analyst/Admin approval after hard-constraint check passes (Q1 default). No auto-approve.

## Behavior
Enables ESS associates to request a shift swap or giveaway from a published schedule, accept/claim eligible opportunities, and lets Admin/Analyst decide requests. A swap/giveaway follows: requester creates request against own published assignment → target colleague accepts (or eligible colleague claims giveaway/open shift) → system runs hard-constraint check → request becomes `pending_approval` → Admin/Analyst approves or declines (Q1 default: explicit approval). Approval never mutates published schedule data; it creates/reuses a draft version for the affected site/week, applies the assignment change in that draft, and emits notifications. Open shifts (published `employee_id=null` assignments) are listable/claimable by ESS; giveaway offers an assignment to an open pool until claimed or expired.

## Acceptance criteria
1. **AC-B22-1 (migration `0015_swap_requests`):** Alembic migration creates/aligns `swap_requests` per foundation §4 (kind/status enums, FKs to schedules/assignments/employees/users, indexes, `kind='giveaway' → target_assignment_id is null` check, expiry/decision fields). Adds only additive indexes needed for inbox/expiry queries. `alembic upgrade head` on empty DB passes; schema/payroll guard passes.
2. **AC-B22-2 (state machine):** Legal transitions: create (`swap|giveaway`) on published schedule by assignment owner → `open`; `open` → `withdrawn` (requester) | `expired` (expiry job) | `accepted` (eligible target; giveaway open-pickup allowed when target_employee_id null). `accepted` → `pending_approval` recorded atomically only after hard-constraint check passes; failed check returns 409 `code=swap_constraint_violation` with violation details and leaves request `open`/`accepted` not persisted as pending. `pending_approval` → `approved|declined` (Admin/Analyst only). Any other transition returns 409 `code=invalid_transition`. All transitions audited.
3. **AC-B22-3 (create swap/giveaway):** `POST /api/v1/me/swap-requests` accepts own `requester_assignment_id` (published), `kind`, optional `target_employee_id`+`target_assignment_id` for swap, reason. Validates: session owns requester assignment; schedule published; target is different employee/same site/week context; swap target assignment belongs to target; giveaway has no target assignment. Idempotency-Key supported. ESS cannot supply requester employee id.
4. **AC-B22-4 (target minimal-view API):** `GET /api/v1/me/swap-candidates?schedule_id=&date=&shift_template_id=` returns only minimal fields for eligible published assignments: `employee_display_name`, `team_name`, `date`, `shift_template_name`, `assignment_id` (opaque for request). No emails, IDs beyond assignment, phone, skills, or other PII. Scoped to same site/week and excludes requester. 404/no-leak for inaccessible schedules.
5. **AC-B22-5 (giveaway/open pool + claim):** Giveaways (`kind=giveaway`, no target) appear in `GET /api/v1/me/open-shifts` as claimable pool items alongside published open-shift assignments (`employee_id=null`). `POST /api/v1/me/open-shifts/{assignment_id}/claim` creates/advances a claim request for an open shift; `POST /api/v1/me/swap-requests/{id}/accept` claims a giveaway. Both require eligibility (active employee, same site, required skill/role match when configured, no conflicting same-day assignment). Result enters constraint check → `pending_approval`.
6. **AC-B22-6 (constraint check):** Before `pending_approval`, system evaluates hard constraints for affected employee(s)/date(s): availability, approved time-off, required skill, one-shift/day, max hours/week, max consecutive days, fixed-pattern rule where applicable (reusing B17 constraint service/interface). Violations return structured 409; no partial state written.
7. **AC-B22-7 (approval creates draft, no publish mutation):** On approve, in one transaction: mark request approved (`decided_by/at`); create or reuse draft schedule version for affected site/week via B16 "new version from published" logic (idempotent if draft exists); apply swap/giveaway/claim to draft assignments only (swap exchanges assignees; giveaway/claim moves requester out and assignee in or creates open shift as needed); never update published schedule rows. Audit `swap.approve` with before/after and linked draft schedule id. Decline marks declined with reason, no schedule mutation.
8. **AC-B22-8 (notifications):** Notification service (B21) emits on create-to-target (swap offered), accept, approve, decline, withdraw, expiry for relevant parties (requester, target/claimant, Admin/Analyst decision scope). Payload includes `kind`, `swap_request_id`, `schedule_id`, `link`. Missing recipients/feature data is no-op; notification failure does not roll back domain commit.
9. **AC-B22-9 (RBAC/CSRF/audit/OpenAPI):** Endpoints enforce foundation RBAC: ESS self-scope create/accept/withdraw/read own and claim open shifts; Admin/Analyst read+decide; no cross-employee data beyond AC-B22-4 minimal view. All mutations require CSRF; approve/decline accept Idempotency-Key. Audit events: `swap.create|accept|approve|decline|withdraw|expire|claim`. OpenAPI declares `x-permission`, problem+json codes; `make api-check` clean.
10. **AC-B22-10 (expiry/job/visibility):** Worker expiry job marks overdue `open`/`accepted` requests `expired` (audited, notified) based on `expires_at` (default from settings, e.g. 48h; capped before shift start). Expired/cancelled requests cannot transition. ESS sees own requests and claimable open shifts only for published schedules; drafts never exposed.

## Non-goals
- No approvals-inbox UI (B23) beyond decide API needed for approval flow.
- No auto-approval (Q1 default is Analyst/Admin decision).
- No partial-shift swaps, multi-assignment swaps, or cross-site swaps.
- No payroll/cost/money fields; no email/SMS/push.
- No direct published-schedule mutation; no solver re-optimization run.
- No manager role or external HRIS/calendar sync.

## Interfaces / data
- **Migration:** `backend/alembic/versions/0015_swap_requests.py` (after 0014). Reuse foundation enums `swap_kind`, `swap_status`; add only missing values/indexes if needed.
- **Table:** `swap_requests` per foundation §4 (`schedule_id` published, requester/target employee+assignment refs, kind, status, reason, accepted_at, decided_by/at, decision_note, expires_at, timestamps). No new PII columns.
- **APIs (`/api/v1`):**
  - `GET/POST /me/swap-requests` (list own, create)
  - `GET /me/swap-requests/{id}`; `POST /me/swap-requests/{id}/withdraw`
  - `POST /me/swap-requests/{id}/accept` (target/eligible claimant)
  - `GET /me/swap-candidates` (minimal target view)
  - `GET /me/open-shifts` (published open assignments + open giveaways)
  - `POST /me/open-shifts/{assignment_id}/claim`
  - `GET /swap-requests` (Admin/Analyst, filters status/site/date/kind)
  - `GET /swap-requests/{id}`; `POST /swap-requests/{id}/approve`; `POST /swap-requests/{id}/decline`
- **Settings:** reuse/add `schedule.defaults.swap_expiry_hours` (default 48, validated) under existing settings pattern.
- **Hooks/services:** B16 new-version/copy service; B17 hard-constraint evaluator; B21 `notify()`; worker job `swap_expire`.
- **Security:** session-bound ESS identity; no client employee_id; CSRF on mutations; rate-limit mutating endpoints; audit in same transaction; minimal-view payload redaction.

## Test plan
- `pytest backend/tests/integration/test_swap_requests_migration.py -k 0015` — AC-B22-1.
- `pytest backend/tests/integration/test_swap_state_machine.py` — AC-B22-2/10 (legal/illegal transitions, expiry, idempotent decline/approve guards).
- `pytest backend/tests/integration/test_swap_create_accept.py` — AC-B22-3/4/5 (swap+giveaway create, minimal-view fields only, claim/accept eligibility, no-leak).
- `pytest backend/tests/integration/test_swap_constraints.py` — AC-B22-6 (availability/time-off/skill/one-shift/max-hours/consecutive-day violations block pending_approval).
- `pytest backend/tests/integration/test_swap_approval_draft.py` — AC-B22-7 (approve creates/reuses draft, applies change only in draft, published unchanged, decline no mutation).
- `pytest backend/tests/integration/test_swap_notifications.py` — AC-B22-8 (notify calls/payloads for create/accept/approve/decline/withdraw/expire; no-op safety).
- `pytest backend/tests/integration/test_swap_rbac_audit.py` — AC-B22-9 (RBAC matrix allow/deny, ESS isolation, CSRF, audit events, OpenAPI x-permission).
- `pnpm -C frontend test --run src/features/ess` (extend swaps placeholder to real flow) — AC-B22-4/5/9 (minimal view rendering, claim/create UX states, error handling).
- `make api-check` / CI green (ruff, mypy, pytest, vitest, openapi diff, schema guard).

## Risk tier
**Tier 2 (normal).** Additive migration/endpoints and worker expiry job; touches published-schedule-adjacent workflow but preserves immutability by writing only draft versions. Main risks: data leak via target view (mitigated by explicit minimal-field serializer/tests) and incorrect draft mutation on approval (mitigated by transaction + published-row immutability assertions).

## Rollback
Revert PR and redeploy prior image. Migration 0015 is additive/forward-only; if applied before dependent data, restore DB from pre-deploy backup. Disable swap routes/UI via revert; existing notifications/schedules remain valid.

## Open decisions
- None (resolved 2026-12-30; see Owner decisions above).