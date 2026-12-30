# Cloudflare edge setup

Idempotent setup for LibreSchedule's Cloudflare free-plan edge (tunnels, DNS,
and Cloudflare Access on QA only). Python 3 standard library only; no
dependencies to install.

## Run

```bash
# Preview (GET only; no changes, no state written)
CLOUDFLARE_API_TOKEN='<api token>' python3 tools/cloudflare/setup.py --dry-run

# Apply
CLOUDFLARE_API_TOKEN='<api token>' python3 tools/cloudflare/setup.py
```

Re-running is safe and idempotent: existing tunnels are reused (never deleted
or recreated), tunnel configurations are compared and only updated when they
differ, DNS records are created or updated in place, and the QA Access app is
reused if present. On a second run with nothing changed the script makes only
`GET` requests and reports 0 created / 0 updated.

Optional arguments:

| Argument | Purpose |
|---|---|
| `--dry-run` | GET only. Reports what would change; does not write state. |
| `--account-id ID` | Choose a specific Cloudflare account (useful when the token sees several and none is named like `LibreSchedule`). |
| `--zone-name NAME` | Choose the zone explicitly (needed when several zones are visible and none uniquely matches `libreschedule`). |

## Environment variable

| Variable | Required | Purpose |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | yes | Cloudflare API token for setup. Read from the environment only; never written to disk or printed, including in errors. All known secrets (API token and tunnel tokens) are scrubbed from error output. |

If `CLOUDFLARE_API_TOKEN` is missing the script prints a clear error and does
nothing. Never pass the token on the command line, commit it, or paste it into
chat/logs.

The token needs these account/zone permissions for the full run:

- Account: Cloudflare Tunnel: Edit (create/list tunnels, read tunnel tokens, set ingress)
- Account: Account Settings: Read / Zone: Zone: Read (discover accounts and zones; alternatively pass `--account-id` / `--zone-name`)
- Zone: DNS: Edit (create/update CNAME records on the active zone)
- Account: Access: Apps and Policies: Edit (QA Access application; optional — a permission error here is recorded as a warning and the run continues)

If the token is invalid, inactive, or missing a required permission the script
reports `BLOCKED` with the Cloudflare error codes/messages.

## What it does

1. Verifies the token (`GET /user/tokens/verify`) and prints its status
   (`active`/`inactive`).
2. Discovers the account and zone. A zone that is `pending` (nameservers not
   yet delegated) is reported with its nameservers; tunnels and their ingress
   configuration are still managed, but DNS and Access are skipped until the
   zone becomes `active`. If no zone exists, tunnels are still created and the
   script reports `NEEDS ZONE`.
3. Manages two Cloudflare Tunnels: `libreschedule-prod` and `libreschedule-qa`
   (created with `config_src: cloudflare` if missing, reused otherwise).
4. Desired ingress (PUT on `/configurations`), with origin ports as
   **placeholders** until the compose stacks exist:

   | Environment | Hostname | Origin service |
   |---|---|---|
   | prod | `app.<zone>` | `http://localhost:8080` |
   | qa | `qa.<zone>` | `http://localhost:8081` |

   Each ingress ends with the catch-all `http_status:404`. Change the origins
   in `ENVIRONMENTS` in `setup.py` when the stacks are built and re-run.
5. DNS (active zone only): proxied `CNAME` records `app.<zone>` and
   `qa.<zone>` pointing at `<tunnel-id>.cfargotunnel.com` (`ttl: 1`,
   managed-by comment). Missing records are created; records with the same name
   are updated in place via `PUT` if type/content/proxied/ttl/comment differ.
6. Access (active zone only, **QA hostname only**): ensures the account has an
   Access organization (if missing, one creation attempt is made; normally this
   is a 1-click step in the Zero Trust dashboard) and creates a self-hosted app
   `LibreSchedule QA` for `qa.<zone>` with a 24h session and an allow policy for
   `srinu1354@gmail.com` (email OTP). If the API wants reusable policies
   instead of inline policies, the script creates the policy separately and
   attaches it by id. No Access app is created for prod.

**Nothing is ever deleted** — no `DELETE` requests are made. Extra zones,
records, tunnels, or Access apps created by hand are left alone. Existing DNS
records with the same name are updated, not removed.

## Secrets and state

- `tools/cloudflare/.state.json` is written with mode `600` on apply (not on
  dry-run) and is excluded via `.gitignore` (`tools/cloudflare/.state*`).
- It contains the account/zone ids and status, tunnel ids/hostnames/origins,
  **tunnel tokens** (needed by `cloudflared` on the host), and the Access app id
  (if present), timestamps, counts, warnings, and manual follow-ups.
- **Tunnel tokens are secrets and are never printed** — read them from
  `.state.json`. The API token is never stored in the state file.
- Rotation: the API token is used only for setup and can be rotated or revoked
  in the Cloudflare dashboard once setup is done; re-running setup needs a
  valid token again. If a tunnel token is ever exposed, rotate that tunnel in
  the Cloudflare dashboard (or recreate it manually) and update the host's
  `cloudflared` configuration. State saved earlier can be deleted freely; a
  re-run rebuilds it (tunnel tokens for existing tunnels are fetched again via
  the API).

## Manual follow-ups the script cannot do for you

- **Nameserver delegation:** the owner must add the zone to Cloudflare and
  change the registrar's nameservers to the ones printed by the script (or use
  a free subdomain with NS delegation, such as is-a.dev). Until then the zone
  status is `pending` and DNS/Access are skipped.
- **Access organization:** if the account has no Access organization yet and
  the API refuses to create one (expected), open the Cloudflare Zero Trust
  dashboard once to create the team name/domain, then re-run the script to
  create the QA Access app. The app's policy allows `srinu1354@gmail.com` via
  email OTP.
- **Origin stacks:** the tunnel origins are placeholders
  (`http://localhost:8080` for prod, `http://localhost:8081` for qa). Start
  `cloudflared` with the tunnel tokens from the state file once the compose
  stacks are running.

## Tests

```bash
python3 -m unittest discover -s tools/cloudflare -p 'test_*.py' -v
```

The tests use an in-memory fake Cloudflare API and cover token/env handling,
secret scrubbing, retries (`Retry-After` and 5xx backoff), account/zone
discovery, pending/missing zones, DNS updates without deletion, Access
fallbacks and permission warnings, dry-run GET-only behavior, and second-run
idempotency.
