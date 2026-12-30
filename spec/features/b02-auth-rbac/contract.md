# Feature: B02 — Auth, sessions, RBAC, audit core

**Status: APPROVED FOR BUILD — Product Owner sign-off 2026-12-30**

Source of truth: `spec/features/foundation/contract.md` (§4 entities, §5 matrix, §9 security, AC-4…AC-8), `docs/plan/03-build-plan.md` (§1 DoD, §4 B02 row, §3 security baseline). Naming follows foundation §4 where the brief deviates (see Open decisions).

## Owner sign-off decisions (2026-12-30)

Resolving the three open items in §11:

1. **Reset token TTL = 24 h** (per the brief, §9 foundation's 1-hour note superseded). Implemented as `RESET_TOKEN_TTL_HOURS=24`; invite tokens remain 7 d.
2. **Sessions = idle 12 h / absolute 7 d, sliding refresh deferred.** `SESSION_IDLE_HOURS=12`, `SESSION_ABSOLUTE_HOURS=168`; absolute expiry is fixed at creation, idle is enforced via `last_seen_at`, and sliding extension of the absolute deadline is explicitly deferred to a later slice.
3. **Naming follows foundation §4: `role_code` FK on `users`, `active` bool (no `role_id` int PK, no `is_active`).** Contract §2 already reflects this.

## 1. Purpose & scope

Add email+password sign-in over cookie sessions; make the API permission-aware (every route declares an `x-permission`); record append-only audit for all mutations.

In scope: `roles`, `users`, `sessions`, `user_tokens`, `audit_log` (one Alembic migration `0002_auth_rbac`); Argon2id; cookie sessions; CSRF; login rate-limit + lockout; permission map + `x-permission` + matrix test; invite/reset tokens; append-only audit trigger + DB trigger guarding UPDATE/DELETE; audit event set.

Out of scope: OIDC/SSO (reserved fields only), email delivery (v1 = copyable one-time links shown to Admin), ESS self-service password reset (Admin resets), MFA, per-session listing UI (API only here; UI is B03/B11), generated TS client (B03).

## 2. Entities & schema (`0002_auth_rbac`)

Foundation §4 columns win over the brief (noted in Open decisions). One migration, forward-only, no tables today beyond baseline.

- `roles` — `code` text PK, `name`, `description`; seeded `admin`, `analyst`, `ess`; read-only via API.
- `users` — `id` identity PK, `email` citext unique, `display_name`, `password_hash`, `role_code` FK→roles, `employee_id` FK→employees NULL (reserved, nullable until B06), `active` bool, `must_change_password` bool, `external_subject` text NULL, `last_login_at`, `created_at`, `updated_at`; unique(lower(email)).
- `sessions` — `id`, `user_id` FK, `token_hash` bytea (SHA-256), `csrf_token_hash` bytea NULL, `created_at`, `last_seen_at`, `expires_at`, `revoked_at` NULL, `ip` inet NULL, `user_agent` text NULL; unique(token_hash); index(user_id, expires_at). Raw token never stored.
- `user_tokens` — `id`, `user_id` FK, `kind` token_kind (`invite|reset` — foundation enum; see Open decisions), `token_hash` bytea, `expires_at`, `used_at` NULL; unique(token_hash); index(user_id).
- `audit_log` — `id`, `at` timestamptz, `actor_user_id` FK NULL, `actor_role`, `action` text, `resource_type`, `resource_id` bigint NULL, `before` jsonb NULL, `after` jsonb NULL, `ip` inet, `user_agent`, `request_id`; index(at desc), index(resource_type, resource_id), index(actor_user_id, at); DB trigger rejects UPDATE/DELETE.

Enforced: `password_hash`, `token_hash`, `session`, and `csrf_token_hash` are never serialized into any response, and the existing `libreschedule.logging` sensitive-key redaction is reused and extended so those keys never appear in logs (greedy redaction).

## 3. Security mechanics

- Argon2id, params from settings (`m=64 MiB`, `t=3`, `p=4` defaults; `argon2-cffi` added to `pyproject.toml`). Constant-time token/session compare (`hmac.compare_digest`).
- Cookie `ls_session`: `HttpOnly; SameSite=Lax; Path=/; Secure` when base URL is https (always in prod). Session TTL per AD-6: idle 12 h / absolute 7 d (sliding refresh deferred).
- CSRF double-submit: `GET /api/v1/auth/csrf` returns token bound to session; required as `X-CSRF-Token` on POST/PUT/PATCH/DELETE; same-origin check (`Origin`/`Referer` when present).
- Rate limit: 10/min/IP and 5/min/account (in-process buckets, single `api` replica) + DB-backed failure counter; 15 consecutive failures → 15 min lockout (audited `auth.lockout`); 429 with `Retry-After`; success resets counters.
- Permission model: dataclass `Permission(resource, action)` → `{role codes}` map in code; every route declares one cell; enforced server-side; surfaced as `x-permission: resource.action` in OpenAPI (B02).

## 4. Endpoints

Base `/api/v1`. Errors are RFC 7807 `application/problem+json` via existing `ProblemError` (`_STATUS_CODES` extended with `csrf_failure`, `email_exists`, `invalid_credentials`, `password_change_required`).

Auth (no `x-permission` except self actions; login/health/csrf exempt from permission):
- `POST /auth/login` (email+password → sets `ls_session`; 401 `invalid_credentials`, 429, 423 `account_locked` on lockout).
- `POST /auth/logout` (any authenticated; 401 if none).
- `GET /auth/me` (authenticated → own user).
- `GET /auth/csrf` (authenticated → `{csrf_token}`).
- `POST /auth/change-password` (own; requires current password; forces `must_change_password` false; rotates session; revokes other sessions). `x-permission: auth.change_password`.

Admin user management (permission `users.*`, `sessions.*`; Analyst denied; ESS self-scoped `S:R` profile / `S:U` password later):
- `GET /users` (list, paginated) — `users.read`
- `POST /users` (create; 409 `email_exists`) — `users.create`
- `GET /users/{id}` — `users.read`
- `PATCH /users/{id}` (role change `users.update.role`, activate/deactivate `users.update`) — deactivation revokes sessions.
- `POST /users/{id}/reset-password` → one-time `reset` token — `users.reset`
- `POST /users/{id}/invite` → one-time `invite` token link (no email) — `users.invite`
- `POST /auth/accept-invite` (token → set password, create session) — uses `user_tokens` kind `invite`.

Audit:
- `GET /audit` — `audit.read`; Admin full + export (`audit.export`), Analyst scoped to workforce/schedule/import/forecast actions; filters actor/action/resource/date; paginated; secrets redacted.

## 5. Invariants & edge cases

- Inactive user cannot authenticate (401 `invalid_credentials` to avoid enumeration; 403 on existing session for non-auth routes).
- Revoked/expired session → 401 `unauthenticated`.
- Invite/reset tokens single-use with expiry (invite 7 d; reset TTL per Open decisions), consumed atomically in one transaction; reuse → 401.
- Deactivated user's sessions revoked immediately.
- Last-admin guard: cannot deactivate or demote the final active Admin → 409.
- `must_change_password` blocks all non-auth endpoints except logout → 403 `password_change_required`.
- `audit_log` append-only: no update/delete endpoints; trigger rejects direct UPDATE/DELETE.
- Every mutating endpoint writes an audit event (verb set §9): `auth.login.success|failure`, `auth.logout`, `auth.lockout`, `auth.password_change`, `user.create|update|disable|invite|reset`, `session.revoke`.

## 6. Acceptance criteria

| ID | Criterion | Evidence |
|---|---|---|
| AC-B02-1 | `alembic upgrade head` from empty DB creates `roles`,`users`,`sessions`,`user_tokens`,`audit_log`; roles seeded admin/analyst/ess. (foundation AC-8) | `test_migrations.py`, `python -m alembic upgrade head` |
| AC-B02-2 | Passwords stored only as Argon2id hashes (`m=64MiB,t=3,p=4`); `password_hash` never serialized, never in logs/responses. (AC-5) | `test_auth_security.py` |
| AC-B02-3 | Login success sets `ls_session` HttpOnly+SameSite=Lax (+Secure prod); session token stored SHA-256-hashed only, raw token never persisted. (AC-5) | `test_auth_security.py` |
| AC-B02-4 | Wrong password → 401, no account enumeration; 10/min/IP + 5/min/account; 15 failures → 15 min lockout audited; success resets counters; 429 + Retry-After. (AC-6) | `test_rate_limit.py` |
| AC-B02-5 | Inactive user cannot authenticate; revoked/expired session → 401. | `test_sessions.py` |
| AC-B02-6 | State-changing method without valid `X-CSRF-Token` → 403 `csrf_failure`; token issued by `/auth/csrf`. (AC-5) | `test_csrf.py` |
| AC-B02-7 | Permission map enforced; matrix test asserts allowed 2xx vs denied 403 per role for B02 resources; denied mutations not audited as mutations. (AC-4) | `test_rbac_matrix.py` |
| AC-B02-8 | Every B02 route (except login/health/csrf) declares `x-permission`; generated OpenAPI == committed. (AC-3) | `test_openapi_contract.py`, `make api-check` |
| AC-B02-9 | Mutations emit audit rows (verb set §5) with actor/role/resource/before-after, secrets redacted; role change + password change + invite consume each write before/after; no update/delete for `audit_log`, trigger rejects direct UPDATE/DELETE. (AC-7) | `test_audit.py` |
| AC-B02-10 | Deactivating a user revokes active sessions; subsequent requests → 401. | `test_sessions.py` |
| AC-B02-11 | Last-admin guard: final active Admin cannot be deactivated/demoted → 409. | `test_users.py` |
| AC-B02-12 | `must_change_password` blocks all non-auth endpoints except logout (403 `password_change_required`). | `test_auth_security.py` |
| AC-B02-13 | Invite/reset tokens single-use, expiry enforced, consumed atomically; reuse → 401. | `test_user_tokens.py` |
| AC-B02-14 | Change-password requires current password, rehashes, clears `must_change_password`, rotates session, revokes others. | `test_auth_security.py` |
| AC-B02-15 | `GET /audit` paginated + filterable (actor/action/resource/date); Admin full, Analyst scoped; no secret in responses; `test_no_payroll_schema` stays green. | `test_audit.py`, `test_no_payroll_schema.py` |

## 7. Test plan

- Unit (no DB): hashing, token compare, lockout math, CSRF, permission map — `python -m pytest -m "not integration"`.
- Integration (live Postgres, compose service, `DATABASE_URL` gate, existing `integration` marker): `python -m pytest -m integration`.
- Lint/type: `python -m ruff check .` ; `python -m mypy .`.
- Contract: `make api-check` (OpenAPI diff). CI wiring: B02 adds `test_auth_security.py`, `test_rate_limit.py`, `test_csrf.py`, `test_rbac_matrix.py`, `test_audit.py`, `test_user_tokens.py`, `test_sessions.py`, `test_users.py`, `test_migrations.py`; CI runs unit on Postgres service and integration with `DATABASE_URL` exported.

Security-negative checklist (manual, recorded in PR): no plaintext password in DB dump; no token/hash in API responses or structured logs; cookie flags verified over https; direct `UPDATE audit_log` rejected by trigger.

## 8. Non-goals

OIDC/SSO; email delivery; ESS self-service reset; MFA; role editor UI; per-session management UI; generated TS client; sliding session refresh.

## 9. Risk tier

1 (irreversible: creates the identity/authorization/audit trust boundary every later slice depends on).

## 10. Rollback

Forward-only migrations: rollback = restore backup taken before deployment (documented upgrade path); no in-place downgrade. The migration adds only new tables, so reverting the release restores the pre-B02 schema.

## 11. Open decisions (owner, ≤3)

1. **Reset token TTL** — foundation §9 says reset 1-hour; this brief says 24 h. Confirm one (proposed: 24 h per brief).
2. **Session defaults** — confirm idle 12 h / absolute 7 d (AD-6); sliding refresh deferred to a later slice.
3. **Naming** — brief uses `role_id`/`is_active`; foundation §4 uses `role_code` FK / `active`. Contract follows foundation. Confirm no `role_id` int PK is wanted.
