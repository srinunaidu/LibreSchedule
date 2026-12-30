# Feature: B03 — Web shell, sign-in, Admin user management

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30**

Source of truth: `docs/plan/03-build-plan.md` (§4 B03 row, §3 "API docs" + "Accessibility/i18n"), `docs/plan/04-ux-ui.md` (§3 design system, §4 GEN/ADM screens, §5 flow 7, §7 errors), `spec/features/b02-auth-rbac/contract.md` (endpoints + CSRF/session mechanics), `spec/features/foundation/contract.md` (AD-6/A9 cookie+CSRF, RBAC matrix).

## 1. Purpose & scope

Build the authenticated SPA shell plus the sign-in / forced-change / invite flows, and the Admin Users & invitations UI. B02 already ships the backend endpoints — B03 consumes them and adds: the generated TypeScript API client, client-side CSRF handling, routing with role-aware guards, the shared string catalog, and the 403/404/500 pages.

In scope: app shell (sidebar, top bar, user menu, role nav, notification-bell placeholder), sign-in, forced-password-change gate, forgot-password page (v1: "contact your Admin"), Users list + create/invite + detail (role change, activate/deactivate, reset), 403/404/500, session-expiry handling, generated TS client, `strings.ts` catalog.

Out of scope: Analyst/ESS modules, dashboard content (B25), email delivery (v1 = copyable one-time links), notification service (bell is a placeholder; B21), audit viewer UI (B11), dark mode.

## 2. Frontend architecture (PROPOSED)

- React 18 + TS + Vite (existing scaffold). **React Router** for routing with role-aware route guards; **TanStack Query** for server state (cache/invalidate) and mutations. Hand-written fetch is replaced by the generated typed client; no other fetch paths (foundation AD-9).
- **Generated client:** `openapi-typescript` + `openapi-fetch` from `api-spec/openapi.yaml` → `frontend/src/api/generated`. `make web-gen` regenerates; CI fails if it is non-diffing-drift (mirrors `make api-check`, `check_openapi.py`).
- **CSRF double-submit (AD-6):** token from `GET /api/v1/auth/csrf`, sent as `X-CSRF-Token` on POST/PUT/PATCH/DELETE; on `403 csrf_failure` re-fetch token and retry once.
- **Strings:** single `src/i18n/strings.ts` (English v1); no user-visible text in components (test/lint-guarded).
- **Design tokens:** existing `src/styles.css` (already mirrors `04-ux-ui.md` §3 — light theme only).
- **Session / auth state:** `GET /auth/me` on boot; `401` → sign-in with return path; `403 password_change_required` → forced-change gate.

## 3. Screens / components

| Screen | Purpose | Key elements / states |
|---|---|---|
| App shell | Frame | Sidebar 240/56 px, top bar (title, page header), user menu (Profile, Change password, Sign out), role-filtered nav, notification bell placeholder |
| Sign-in | Enter app | Email, password+toggle, submit; invalid creds; 429+`Retry-After`; lockout message; "session expired" notice; forgot-password link |
| Forced-change gate | `must_change_password` | Current password + new password; block all routes; success → role home |
| Forgot password | Recovery guidance | Single message "contact your Admin" (no enumeration) |
| Users list | Manage accounts | Paginated, search (email/name), role filter, status; loading/empty/error states |
| User create/invite | Add account | Email, role, optional linked associate; one-time invite link shown once, copy button + expiry |
| User detail/edit | Mutate | Role change, activate/deactivate, reset-password (copy link); deactivate-self/last-Admin blocked (409) |
| 403/404/500 | Errors | Plain copy; 403 names permission; 500 reference id only, no stack trace |

## 4. Acceptance criteria

| ID | Criterion | Evidence |
|---|---|---|
| AC-B03-1 | `frontend/src/api/generated` is produced from `api-spec/openapi.yaml`; `make web-gen` rewrites it and CI fails on drift (like `make api-check`). | `make web-gen` clean in CI |
| AC-B03-2 | Unauthenticated access to a protected route (e.g. `/users`) redirects to sign-in; intended path is restored after sign-in. | `authGuard.test.tsx`, Playwright |
| AC-B03-3 | Sign-in success lands each role on its home (Admin/Analyst → Dashboard, ESS → My schedule placeholder) per role. | Playwright with seeded users |
| AC-B03-4 | Every state-changing request sends `X-CSRF-Token` from `/auth/csrf`; missing token rejected (B02 `403 csrf_failure`) and client re-fetches + retries once. | `csrfClient.test.ts`, Playwright |
| AC-B03-5 | A `must_change_password` user is forced through the wizard and cannot reach any other route (guard + server `403 password_change_required`). | `forcedChange.test.tsx`, Playwright |
| AC-B03-6 | Forced change success clears the gate and lands on the role home; reuses B02 `change-password`. | Playwright |
| AC-B03-7 | Users list is paginated, searchable, role/status filterable with loading/empty/error states rendered. | `UsersList.test.tsx` |
| AC-B03-8 | Invite: create user → one-time link shown once (copy + expiry); no email sent; second use of the link shows an error. | Playwright invite accept + reuse |
| AC-B03-9 | Role change and deactivate take effect immediately (nav/landing reflect new role; deactivated user's next request 401 → sign-in). | Playwright |
| AC-B03-10 | Reset-password link is single-use, sets a new password, and lands at role home. | Playwright |
| AC-B03-11 | 403/404/500 pages render correct plain copy (500 = reference id only). | component tests |
| AC-B03-12 | Session expiry (any 401) redirects to sign-in with return path + "session expired" notice. | `sessionExpiry.test.tsx` |
| AC-B03-13 | All user-facing strings come from `strings.ts`; no hardcoded user-visible text in components. | `strings.test.ts` guard |
| AC-B03-14 | Keyboard/focus basics: labelled controls, visible focus ring, skip-to-content, error-summary focus on submit. | component a11y tests |
| AC-B03-15 | E2E sign-in → forced change → dashboard passes on the compose stack with synthetic seeded users. | Playwright in CI |

## 5. Test plan

- Unit/component: `cd frontend && npm test -- --run` (vitest + RTL for guards, CSRF client, UsersList, catalog guard, a11y).
- Lint/type: `cd frontend && npm run lint && npx tsc --noEmit`.
- Client sync: `make web-gen` in CI (non-diffing).
- E2E: Playwright against the compose stack (`docker compose up` service `web`+`api`+`postgres`) using `tests/fixtures` seeded users; flows: sign-in, forced change, invite accept+reuse, role change, deactivate, session expiry. CI wiring extends the existing `frontend` job (add `make web-gen`) and adds an E2E job on compose.
- New tests: `authGuard.test.tsx`, `csrfClient.test.ts`, `forcedChange.test.tsx`, `UsersList.test.tsx`, `sessionExpiry.test.tsx`, `strings.test.ts`, `e2e/*.spec.ts`.

## 6. Non-goals

Analyst/ESS modules; dashboard content; email delivery; notification service; audit viewer UI; dark mode; role editor UI; OIDC/SSO; hand-written fetch paths.

## 7. Risk tier

2 (normal). Adds no DB migration and no backend change; static web assets only.

## 8. Rollback

Revert the PR and rebuild/redeploy the previous `web` image. No migration or schema change; backend (B02) is untouched.

## 9. Owner decisions (resolved 2026-12-30)

1. **State/data + E2E stack** — RESOLVED: TanStack Query v5 + React Router (server cache/routing) and Playwright for E2E.
2. **Generated client tooling** — RESOLVED: `openapi-typescript` + `openapi-fetch` (thin typed fetch) committed to `frontend/src/api/generated`, with `make web-gen` non-diffing in CI like `check_openapi.py` (foundation AD-9 "generated client only").
