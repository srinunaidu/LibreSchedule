# Feature: B03a — Public self-signup, admin approval, and public home page

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30**

**Owner request (recorded exactly):** "Approve sign up and have a home page design to show what product is and once approved send a confirmation" + chose option 3 (public self-signup) with admin approval.

**Depends on:** B02 (auth/sessions/RBAC/audit/CSRF/rate limits), B03 (web shell/router/strings/CSRF client), foundation (3 roles Admin/Analyst/ESS; single-tenant).

## Owner sign-off decisions (2026-12-30)

- Public self-signup (option 3) with admin approval. **Override** the earlier "no email v1" lock: email is now ALLOWED when SMTP is configured.
- Separate `signup_requests` table. Sign in with the password they set (after approval). Default approved role **ESS**; Admin may choose role at approval.
- Re-request after rejection: YES (new pending request allowed). Unauthenticated CSRF token available for home/signup POST: YES.
- SMTP is **optional, off by default**. Config via env/settings (`SMTP_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS`). When enabled, on approval send a confirmation email ("your access is approved, sign in at …") and support "Send test email" (Admin). When disabled or send fails: NEVER block the action; fall back to on-screen/copy-link flow, log/audit the failure. No email verification at signup.
- Rate limit default: 5/minute and 20/hour per IP (hour bound raised from draft 3/hr because 3/hr conflicted with the 5/min limit); values remain env-configurable.

## 1. Purpose & scope

Add a public, unauthenticated home page that explains LibreSchedule and a self-serve "request access" flow. A visitor submits a signup request; an Admin reviews it (approve/reject) in an audited queue. Approval creates a real `users` row; the person then signs in with the password they set at request time. On-screen confirmation is always shown; when SMTP is configured an approval confirmation email is also sent (best-effort, never blocking).

In scope: `signup_requests` table (migration `0003_signup_requests`), public signup endpoint, admin list/approve/reject endpoints, optional SMTP mailer + Admin "Send test email", public Home + Sign up + "request received" confirmation pages, Admin "Pending signups" queue UI, audit/rate-limit/CSRF/enumeration protections.

Out of scope: email verification at signup, CAPTCHA/bot defense beyond rate limiting, SSO/OIDC, self-service password reset, invite-link flow changes (B02 remains), multi-tenant/org selection.

## 2. Data model (migration `0003_signup_requests`, forward-only)

`signup_requests` (separate table; NOT reusing deactivated `users`):
- `id` bigint identity PK
- `email` citext NOT NULL
- `display_name` text NOT NULL
- `password_hash` text NOT NULL (Argon2id, same params/policy as B02; never serialized/logged)
- `status` text/check enum: `pending | approved | rejected` (default `pending`)
- `requested_at` timestamptz NOT NULL default now()
- `reviewed_at` timestamptz NULL
- `reviewed_by` FK→`users.id` NULL
- `review_reason` text NULL (required on reject; optional on approve)
- `resolved_user_id` FK→`users.id` NULL (set on approve)
- Indexes: `(status, requested_at desc)`, `(lower(email))`. Partial unique index on `lower(email)` WHERE `status = 'pending'` to prevent duplicate pending requests while allowing a new request after rejection (and not blocking an existing approved user who already has a `users` row). Service check also treats an email with an existing `users` row / pending request as a generic 202 (no enumeration).

No changes to `users`/`sessions`/`user_tokens` schema.

## 3. Endpoints (all `/api/v1`, RFC 7807 errors, `x-permission` declared except public/auth-exempt)

Public (no session; CSRF required on POST; rate-limited):
- `POST /auth/signup` — body `{email, display_name, password}`. Validates email format, display_name length, password policy (B02). Creates `pending` `signup_requests` row with Argon2id hash. Returns `202 {status:"received", request_id}` always for validly-formed submissions that pass validation/rate limit, including the case where the email is already a user or already has a pending request (no account enumeration). Distinct validation errors (weak password, bad email) return 422 with field errors (no existence signal). `x-permission`: none (public). Rate limit: 5/min/IP and 20/hour/IP (in-process bucket, same mechanism as B02) + 429 `Retry-After`.
- `GET /auth/signup/{request_id}` — public status check by opaque request id only: returns `{status:"pending"|"approved"|"rejected"}` for a known id, 404 for unknown. No email echoed. Rate-limited.

Admin (authenticated; CSRF on mutations):
- `GET /admin/signup-requests` — list/filter by `status` (default `pending`), paginated. `x-permission: signup_requests.read` (Admin, Analyst).
- `GET /admin/signup-requests/{id}` — detail. `x-permission: signup_requests.read`.
- `POST /admin/signup-requests/{id}/approve` — body `{role_code:"admin"|"analyst"|"ess" (default "ess"), review_reason?}`. Atomic approve (see §4). On success sends approval confirmation email when SMTP is enabled (best-effort; failure logged/audited, never blocks). `x-permission: signup_requests.approve` (Admin).
- `POST /admin/signup-requests/{id}/reject` — body `{review_reason}` (required). `x-permission: signup_requests.reject` (Admin).
- `POST /admin/smtp/test` — body `{to_email}`; sends a test email when SMTP is enabled, 409/422 when disabled/misconfigured. `x-permission: smtp.test` (Admin).

OpenAPI (`api-spec/openapi.yaml`) updated; TS client regenerated per B03.

## 4. Approve/reject semantics & invariants

- **Single-use, atomic approve:** in one DB transaction: lock request row `FOR UPDATE`; require `status='pending'`; verify no existing `users` row with same email (else 409 `email_exists` surfaced to Admin only); create `users` row (`email`, `display_name`, `password_hash` copied, `role_code` as selected, `active=true`, `must_change_password=false`, `employee_id` null); set request `status='approved', reviewed_at/by, review_reason, resolved_user_id`; write audit events `signup_request.approved` and `user.create` (source=signup). Transaction commits before any email send; email is best-effort post-commit (failure never rolls back approval). On any DB failure the transaction rolls back fully.
- **Reject:** lock row; require `status='pending'`; set `status='rejected', reviewed_at/by, review_reason` (required, non-empty); audit `signup_request.rejected`. Reject does not create a user.
- **No approve/reject of non-pending:** 409 `invalid_transition`.
- **Role selection:** approver (Admin) may choose `admin|analyst|ess`; default `ess`. Only Admin can reach approve/reject (RBAC).
- **Password:** the password set at signup is the sign-in password after approval (copied hash; never re-hashed differently). B02 login flow applies unchanged.
- **Pending/rejected cannot sign in:** no `users` row exists until approval, so B02 login returns 401 `invalid_credentials` (same as unknown/inactive) — no new enumeration signal, no "pending approval" disclosure on login.
- **Enumeration resistance:** signup POST returns the same 202 "received" shape for duplicate-email/pending cases; no "email already registered" error on the public endpoint. Admin-only views may show the email.
- **Security:** Argon2id hash (B02 params); `password_hash` never in any response/log/audit before/after; CSRF double-submit on POSTs (public signup uses a sessionless double-submit CSRF token/cookie issued by `GET /api/v1/auth/csrf`, which is unauthenticated); rate limits; input length caps (email 254, display_name 120, reason 500); audit_log append-only per B02.
- **Audit events (minimum):** `signup_request.submitted` (no password/hash; stores request_id, email), `signup_request.approved`, `signup_request.rejected`, `smtp.test` (Admin test send; no secrets). Admin actions carry actor.
- **SMTP:** optional, off by default. Settings: `SMTP_ENABLED` (default false), `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS` (default true). When disabled, no send is attempted. When enabled, approval triggers a confirmation email to the request email with login URL (`base_url` + `/signin`); test endpoint sends a test message. On send failure: log error + write audit outcome (failure) but NEVER block/rollback the approval or the test response beyond reporting the send error; approval result remains success.

## 5. Frontend (B03 shell conventions)

Routes (React Router, B03):
- `/` — **Public Home** (unauthenticated). Factual copy: "LibreSchedule — self-hosted workforce scheduling for operations teams" covering forecast, schedule, ESS, reporting; open source (Apache-2.0); single-tenant; no payroll. CTAs: "Sign in" (`/signin`), "Request access" (`/signup`). If session exists (`/auth/me` 200), redirect to role home (Admin/Analyst → Dashboard, ESS → My schedule) per B03. No sensitive data.
- `/signup` — **Request access** form: display name, work email, password + confirm, submit. Shows password policy hint. On success shows confirmation screen.
- `/signup/received/:requestId` — **Request received (on-screen confirmation):** "Your access request was received and is pending admin approval." Shows reference id (`requestId`) for follow-up with Admin; no sensitive info. States clearly: "You'll sign in with the password you set once an admin approves your request." (Email may also be sent when configured — on-screen confirmation is always the source of truth.) Link to sign-in/home.
- `/admin/signup-requests` — **Pending signups queue** (Admin only, behind B03 auth+role guard): table list/filter (pending/approved/rejected), columns requested_at, name, email, status; actions Approve (role picker default ESS) / Reject (reason modal). Loading/empty/error states. Uses generated client + TanStack Query; CSRF via B03 client. Strings in `strings.ts`.

All user-visible strings in `src/i18n/strings.ts`. A11y: labelled controls, focus management, error summary on submit (B03 AC-B03-14 pattern).

## 6. Acceptance criteria

| ID | Criterion |
|---|---|
| AC-B03A-1 | Migration `0003_signup_requests` applies on empty/B02 DB; creates `signup_requests` with columns/constraints/indexes per §2; forward-only. |
| AC-B03A-2 | `POST /api/v1/auth/signup` with valid data creates a `pending` row storing Argon2id hash (B02 params); returns 202 `{status:"received",request_id}`; response/logs never contain `password_hash`. |
| AC-B03A-3 | Signup is enumeration-resistant: same 202 shape for a new email, an existing-user email, and an already-pending email; weak/invalid field yields 422 (no existence leak). |
| AC-B03A-4 | Signup POST requires valid CSRF (sessionless double-submit token available unauthenticated) and is rate-limited (5/min/IP, 20/hour/IP); over-limit returns 429 + `Retry-After`; invalid CSRF returns 403 `csrf_failure`. |
| AC-B03A-5 | Pending/rejected request does not create a `users` row and cannot sign in; login returns 401 `invalid_credentials` (no pending-approval disclosure, no enumeration). |
| AC-B03A-6 | `GET /api/v1/admin/signup-requests` lists/filterable by status, paginated; requires Admin/Analyst read (`signup_requests.read`); ESS/unauth get 401/403 per B02 rules. |
| AC-B03A-7 | Approve (Admin, role selectable default ESS) atomically creates active `users` row (must_change_password=false, password_hash copied) + marks request approved + sets resolved_user_id; emits `signup_request.approved` and `user.create` audit rows; single-use (second approve → 409). |
| AC-B03A-8 | Reject (Admin, reason required) marks request rejected, audited `signup_request.rejected`; single-use (second reject/approve → 409). |
| AC-B03A-9 | After approval the user signs in with the password they set at signup (B02 login success); rejected user still cannot sign in. |
| AC-B03A-10 | Public home `/` renders factual product copy + Sign in / Request access CTAs; unauthenticated access allowed; authenticated user redirects to role home. |
| AC-B03A-11 | Signup page submits to API; on success shows on-screen confirmation "request received, pending admin approval" with reference id and explicit sign-in-after-approval notice (on-screen confirmation always shown). |
| AC-B03A-12 | Admin "Pending signups" UI lists requests and performs Approve/Reject with role picker; uses generated client, CSRF, strings catalog; no hardcoded user-visible text. |
| AC-B03A-13 | OpenAPI declares new endpoints with `x-permission` on admin routes; `make api-check` / client regen clean. |
| AC-B03A-14 | `password_hash` never appears in any API response, audit payload, or logs (redaction); `test_no_payroll_schema` remains unaffected (no payroll fields). |
| AC-B03A-15 | SMTP optional/off by default. When enabled, approval sends a confirmation email and Admin can send a test email (`POST /admin/smtp/test`, Admin-only). When SMTP is disabled or a send fails, the approve/test action is NOT blocked (approval still succeeds); failure is logged/audited. No email verification at signup. |
| AC-B03A-16 | Re-request after rejection is allowed (new pending row) while duplicate pending request is still enumeration-safe (same 202).

## 7. Test plan

- Backend unit: password policy reuse, rate-limit buckets, enumeration-safe response shaping, status transition guards, mailer send/no-send/failure handling.
- Backend integration (Postgres): migration 0003; signup happy path + duplicate/pending/existing-user enumeration sameness; approve creates user+audit atomic; reject; single-use conflicts; approved user can login; pending cannot login; re-request after rejection; RBAC matrix for admin endpoints; CSRF on POST; rate limit 429; SMTP mocked (enabled sends, disabled no-op, failure does not block approval).
- Contract: `make api-check` (OpenAPI drift) after adding endpoints.
- Frontend: component tests (Home renders CTAs, redirect when authed; Signup form validation + success confirmation; Admin queue list/approve/reject states); `strings.ts` guard.
- Security-negative: no password/hash in logs/responses; signup 202 indistinguishable for existing email.

## 8. Non-goals

- Email verification at signup / magic-link verification.
- CAPTCHA / advanced bot mitigation / WAF rules.
- SSO/OIDC, MFA.
- Self-service account deletion or duplicate-request management UI beyond admin queue.
- Admin-set password for signup approvals (user keeps self-set password).

## 9. Risk tier

**1 (irreversible / auth-public surface).** Creates a public unauthenticated write endpoint and a new identity-creation path; touches auth/RBAC/audit and persists PII (email, name, password hash).

## 10. Rollback

Forward-only migration: rollback = restore DB backup taken before deploy + revert release (same as B02). `0003` adds one new table only; no mutation of existing tables; reverting code removes endpoints/UI. If approved users were created, they remain valid `users` rows (standard admin disable applies).

## 11. Resolved decisions

- CSRF on public signup: `/auth/csrf` is available unauthenticated (sessionless double-submit token/cookie) so the B03 client stays uniform.
- Duplicate-email after rejection: allowed (partial unique on pending only).
- Email confirmation: on-screen confirmation is always shown; SMTP confirmation email is optional/best-effort when configured (owner override of no-email v1).
