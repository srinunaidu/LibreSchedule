# Feature: B21 — ESS portal + notifications service

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced).  
**Plan ref:** `docs/plan/03-build-plan.md` B21 (F#16 part) · Depends: B03, B08, B09, B16  
**Foundation refs:** `spec/features/foundation/contract.md` §4 (`notifications`), §5 RBAC (`notifications` S:Full, `/me/*` self-scope), §9 (audit/CSRF/rate limits/problem+json/cursor pagination), AC-15, AC-21; Owner amendments (2026-12-30: in-app notifications only, no email).  
**UX refs:** `docs/plan/04-ux-ui.md` ESS nav, ESS-01..ESS-06, §6 notifications copy (draft).

## Owner decisions (recorded, 2026-12-30)
1. **Swaps/giveaways page:** placeholder-only in B21 (read-only/coming-soon, no mutations). Full swaps/giveaways/open-shift workflow ships in B22.
2. **Schedule "change" notification trigger:** assignment diff vs prior published site/week version, computed on publish. First publish for a site/week notifies affected employees as "schedule published" (new). Republishing a new version notifies affected employees whose assignments changed vs prior published version as "schedule changed" (with old/new detail).

## Behavior
Delivers the ESS portal for associates (mobile-responsive browser) and a minimal in-app notifications service. ESS can view own published schedule (week/month, upcoming, change/new badges, published-only), manage time-off and availability via existing `/me/*` flows, see swaps/giveaways/open-shifts as a read-only placeholder panel pointing to B22, read notifications, and edit profile/change password. Notification service stores owner-scoped in-app rows, exposes list/read/unread APIs polled every 30s, and wires creation hooks for schedule publish/change, time-off decision, swap state change, and alert trigger.

## Acceptance criteria
1. **AC-B21-1 (ESS nav/shell):** ESS sees only ESS nav (My schedule, Time-off, Availability, Swaps & open shifts, Notifications, Profile). Role guard blocks Admin/Analyst-only routes; direct URL to non-ESS pages returns 403 UI state. Mobile layout uses compact ESS nav (bottom/tab pattern per UX) at small widths; touch targets >= 44px for primary actions.
2. **AC-B21-2 (My schedule, published-only):** `GET /api/v1/me/schedule` (cursor, `from`,`to`) shows only published assignments for the session-linked employee; week (default) and month views, today highlight, upcoming list. Draft/archived/other-employee data never returned (no-leak 404/empty). UI shows "New"/"Change" badges when assignment version metadata indicates first-publish or changed-vs-prior published version; empty state "No schedule published yet for this week".
3. **AC-B21-3 (Time-off & availability):** ESS Time-off page uses existing B09 `/api/v1/me/time-off` endpoints (form, history, cancel pending) with no privilege escalation. ESS Availability page uses existing B08 `/me` availability endpoints (weekly grid + exceptions, add/remove) and surfaces B16 change-request result when a published-shift impact is returned. No client-supplied employee_id accepted.
4. **AC-B21-4 (Swaps/giveaways placeholder):** ESS Swaps & open shifts page renders a read-only placeholder state explaining swaps/giveaways/open-shift claims arrive in B22; no mutation actions. If B22 APIs are absent, page shows empty/coming-soon state without errors.
5. **AC-B21-5 (Profile/password):** `GET/PATCH /api/v1/me/profile` returns/updates only session user's display/profile fields allowed by existing user model (no role/employee linkage escalation). `POST /api/v1/auth/change-password` (existing) works from ESS Profile; password change revokes other sessions per auth contract. Fairness-stats card rendered only when a `/me` stats endpoint exists (feature-detected), else hidden.
6. **AC-B21-6 (Notifications API):** Migration only if needed (foundation `notifications` table already exists) adds missing indexes/constraints for owner-scope query. Endpoints: `GET /api/v1/me/notifications` (cursor paginated, filter `unread_only`), `GET /api/v1/me/notifications/{id}`, `POST /api/v1/me/notifications/{id}/read`, `POST /api/v1/me/notifications/read-all` (idempotent). All scoped to `user_id == session.user_id`; cross-user id returns 404. `x-permission: notifications:read_self|update_self`.
7. **AC-B21-7 (Creation hooks):** A notification service creates in-app rows (same transaction as triggering domain commit, or post-commit with recorded retry-safe hook) for: schedule publish (affected employees with published assignments), schedule change/new published version affecting an employee (old->new shift detail), time-off decision (owner; existing B09 hook retained/compatible), swap state change (requester/target/analyst as applicable), alert trigger (admins/analysts per rule scope). Hooks are no-op safe when target users/feature data absent; payload includes stable `kind`, `link`, resource ids.
8. **AC-B21-8 (Polling/UI):** Notifications inbox shows newest-first list, unread styling, mark-read and mark-all-read, unread filter, deep-link navigation. Top-bar bell shows unread count and refreshes by 30s polling (configurable constant, no websockets/SSE). Poll errors are non-blocking.
9. **AC-B21-9 (RBAC/CSRF/audit/OpenAPI):** All mutating `/me/*` routes require CSRF. No Admin/Analyst data exposed via ESS endpoints. Audit: `notification.read`/`notification.read_all` optional (read-only) not required; profile update emits existing `user.update_self`/audit pattern if present. OpenAPI updated with `x-permission`; `make api-check` clean. Problem+json stable codes.
10. **AC-B21-10 (Perf/isolation):** ESS `/me/schedule` p95 < 500 ms on 10k seed (perf-marked). Integration tests prove ESS cannot see drafts, cannot see other employees' schedules/notifications, and `/me/notifications` never returns another user's rows.

## Non-goals
- No email/push/SMS delivery (in-app only).
- No full swap/giveaway/open-shift workflow (B22) or approvals inbox (B23).
- No new schedule editing/solver/reporting/attendance features.
- No native mobile app; no dark mode.
- No notification preferences/escalation rules (future).

## Interfaces / data
- **APIs (`/api/v1`):** `GET /me/notifications?cursor=&unread_only=`, `GET /me/notifications/{id}`, `POST /me/notifications/{id}/read`, `POST /me/notifications/read-all`; `GET/PATCH /me/profile`; reuse existing `GET /me/schedule`, `/me/time-off*`, `/me/availability*`, `/auth/change-password`, `/auth/me`.
- **Data:** Reuse foundation `notifications` (`user_id`, `kind`, `title`, `body`, `link`, `payload jsonb`, `read_at`, `created_at`). No new PII fields; no secrets in payload.
- **Hook contract:** `notify(user_id, kind, title, body, link, payload)` service callable by B16 publish/change path, B09 decision path (already present), future B22 swap handlers, B24 alert evaluator. Calls from publish path run after successful commit; failures logged, do not roll back domain transaction.
- **Frontend:** `frontend/src/features/ess/` (MySchedule, TimeOff, Availability, SwapsPlaceholder, Notifications, Profile); routes under `/me/*`; ESS nav/bottom bar; bell in `AppShell` wired to unread count.

## Test plan
- `pytest backend/tests/integration/test_notifications_api.py` — AC-B21-6/8/9/10 (list/read/read-all, cursor, unread filter, owner isolation 404/no-leak, CSRF on mutations).
- `pytest backend/tests/integration/test_notifications_hooks.py` — AC-B21-7 (publish creates rows for affected employees; change/version publish creates change notification; time-off decision row present; hook no-op on missing user).
- `pytest backend/tests/integration/test_me_schedule.py` (extend) — AC-B21-2/10 (published-only, draft invisibility, cross-employee isolation).
- `pytest backend/tests/integration/test_ess_profile.py` — AC-B21-5/9 (self-only profile update, role/escalation fields rejected).
- Perf smoke (perf-marked): `/me/schedule` p95 < 500 ms on 10k seed — AC-B21-10.
- `pnpm -C frontend test --run src/features/ess` — AC-B21-1..5,8 (nav guard, schedule states/badges, placeholder, inbox read/poll mock, profile form).
- `make api-check` / CI green (ruff, mypy, pytest, vitest, openapi diff, schema guard).

## Risk tier
**Tier 2 (normal).** Additive endpoints/UI and notification hook wiring; touches auth-adjacent profile/password UX but reuses existing auth mechanisms. Main risk is cross-employee data leak in `/me/*`; mitigated by owner-scope queries and isolation tests.

## Rollback
Revert PR and redeploy prior image. No destructive migration expected; if an index migration was added, it can remain forward-only. Disable ESS nav entry via route guard revert; notifications rows are inert data.

## Open decisions
1. **Swaps page depth:** contract ships a read-only placeholder (no mutations) until B22 lands; confirm this is sufficient for v0.4 acceptance or if B22 must ship in same release.
2. **Schedule "change" trigger:** define as "employee has assignment diff between newly published version and prior published version for same site/week" (publish-time comparison) — confirm this matches owner expectation for "change/new badges" and notification volume.
