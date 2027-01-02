# API guide

LibreSchedule is OpenAPI-first. The committed contract is
[`api-spec/openapi.yaml`](../api-spec/openapi.yaml) (OpenAPI 3.1, generated from
the FastAPI app). The React SPA uses a generated TypeScript client
(`frontend/src/api/generated/schema.d.ts`); there is no hand-written fetch layer.

Interactive Swagger/ReDoc pages are intentionally disabled on the server
(`/docs`, `/redoc`, `/openapi.json` return 404). Use the committed spec or the
generated typed client.

## Contract checks

```bash
make api-check                                  # fails on drift (CI)
python scripts/check_openapi.py                 # same check
python scripts/check_openapi.py --update        # regenerate after API changes
make web-gen                                    # regenerate TS client
make web-gen-check                              # fail if TS client is stale
```

`test_openapi_contract.py` enforces operation ids, permission annotations, and
that every `/api/v1` route except login/health declares auth/permission.

## Base URL and versioning

- All application endpoints live under `/api/v1` on the same origin as the SPA
  (CORS is disabled; same-origin only). The web gateway proxies `/api/*`,
  `/healthz`, and `/readyz` to `api:8000`.
- Health endpoints are unauthenticated:
  - `GET /healthz` → `{"status":"ok"}` (no DB call)
  - `GET /readyz` → `{"status":"ready"}` when DB is reachable and schema is at
    Alembic head, otherwise `503` with a problem document (`db_unavailable`,
    `migration_behind`, `migration_head_unknown`).
- A version-only update check and optional portal updater are documented in
  [ops-portal-update.md](ops-portal-update.md).

## Authentication and sessions

- Email + password login (`POST /api/v1/auth/login`) creates an opaque 256-bit
  session token delivered as an `HttpOnly`, `SameSite=Lax` cookie (`Secure` when
  `BASE_URL` is `https://`). Tokens are stored SHA-256-hashed; no JWT.
- `GET /api/v1/auth/csrf` returns a CSRF token bound to the session. Send it as
  `X-CSRF-Token` on every non-GET request (`POST`, `PUT`, `PATCH`, `DELETE`).
  Missing/invalid CSRF returns `403`.
- Passwords are hashed with Argon2id. Policy: minimum 12 characters, no
  composition rules, small common-password deny-list. First-login/reset flows
  force a password change (`must_change_password=true`).
- Login rate limits: 10/min per IP and 5/min per account; repeated failures
  trigger a DB-backed lockout (15 failures → 15-minute lockout, audited).
  Rate-limited requests return `429` with `Retry-After`.
- Logout (`POST /api/v1/auth/logout`) and password changes revoke sessions.
  Disabling a user takes effect immediately.

Example flow with curl:

```bash
BASE=https://your-host
# 1. Sign in (cookie jar)
curl -sS -c cookies.txt -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"<password>"}' \
  "$BASE/api/v1/auth/login"
# 2. Fetch CSRF token
CSRF=$(curl -sS -b cookies.txt "$BASE/api/v1/auth/csrf" | python3 -c 'import json,sys; print(json.load(sys.stdin)["csrf_token"])')
# 3. Call an authenticated read
curl -sS -b cookies.txt "$BASE/api/v1/auth/me"
# 4. Mutate with CSRF
curl -sS -b cookies.txt -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
  -X POST "$BASE/api/v1/..." -d '{...}'
```

## Errors

Errors use RFC 7807 `application/problem+json` with stable fields:

```json
{
  "type": "about:blank",
  "title": "Conflict",
  "status": 409,
  "code": "invalid_transition",
  "detail": "Human-readable message.",
  "request_id": "..."
}
```

Validation errors may include `errors[]`. Server errors never include stack
traces or SQL. `X-Request-ID` is accepted (validated) or generated and echoed on
responses; logs correlate on it.

## Permissions (RBAC)

Every `/api/v1` route declares an `x-permission` cell; the code-defined map in
`backend/libreschedule/core/permissions.py` maps cells to role sets (Admin,
Manager, Analyst, ESS). Permissions are enforced server-side; the SPA only hides
controls. `GET /api/v1/admin/permissions/matrix` (Admin) returns the full matrix.
Audit mutations include actor, role, resource, before/after (secrets redacted),
request id, IP, and user-agent.

## Pagination, filtering, idempotency

- List endpoints use `?page=&page_size=` (default 50, max 100) and return
  `{items, total, page, page_size}`. ESS self endpoints use cursor pagination
  (`?cursor=`).
- Date filters use `YYYY-MM-DD` (site-local business dates); timestamps are
  RFC 3339 with offset (stored UTC). Site timezones are IANA names.
- `Idempotency-Key` is honoured on import commit, schedule publish, and schedule
  generate.

## Endpoint groups

The OpenAPI spec is the source of truth; route groups under `/api/v1`:

| Group | Prefix / examples |
|---|---|
| Auth / session | `/auth/login`, `/auth/logout`, `/auth/me`, `/auth/csrf`, `/auth/change-password`, `/auth/accept-invite`, `/auth/accept-reset` |
| Users / scopes | `/users`, `/users/{id}`, `/users/{id}/scopes`, `/users/{id}/reset-password`, `/users/{id}/invite` (Admin) |
| Signup requests | `/auth/signup` (public), `/auth/signup/{request_id}`, `/admin/signup-requests` (Admin/Analyst) |
| Org | `/sites`, `/teams`, `/job-roles`, `/skills`, `/shift-blocks`, `/shift-templates`, `/shift-patterns`, `/holidays` |
| Workforce | `/employees`, `/employee-skills`, `/pattern-assignments`, `/availability` |
| Time-off | `/time-off`, `/time-off/types`, `/me/time-off`, `/me/availability` |
| Demand / forecast | `/demand`, `/demand/templates`, `/forecasts` |
| Schedules | `/schedules`, `/schedule-editor`, `/admin/schedule-audit`, `/approvals`, `/open-shifts`, `/swaps` |
| ESS self-service | `/me/*` (schedule, availability, time-off, swaps, notifications, profile, stats) |
| Reports / analytics | `/reports`, `/reports/{kind}/export`, `/reports/analytics/overview` |
| Imports | `/imports` (upload, map/validate, dry-run, commit, templates, errors) |
| Automation / jobs | `/job-schedules`, `/jobs` |
| Setup / config | `/setup`, `/config/export`, `/config/apply` |
| Backups / ops | `/backups`, `/system/status`, `/system/update-check`, `/system/update/apply` |
| Admin / compliance | `/admin/overview`, `/admin/compliance/pack`, `/admin/permissions/matrix`, `/audit` |

Example: trigger an Admin backup (`POST /api/v1/backups`, Admin + CSRF) and
list/download via `GET /api/v1/backups` and
`GET /api/v1/backups/{id}/download?file=db.dump` (see
[backup-restore.md](backup-restore.md)). Headless config apply is also available
on the host via `deploy/config-apply.sh`.

## Versioning and compatibility

- `/api/v1` is the only version. Breaking changes require a new version path
  and corresponding OpenAPI/TS regeneration.
- The committed OpenAPI file is the contract for integrations; CI fails if the
  app and file drift.
- No webhooks or public unauthenticated data endpoints exist; all data APIs
  require a session (except login/signup public flows and health probes).
