# Open decisions and working defaults

**Status:** open register. This document records what is settled, what is still open, and what is being assumed for planning. Nothing here is validated or approved for build unless its status is **LOCKED**.

| Section | Count | Status |
|---|---|---|
| A. Cost and hosting envelope | 1 | LOCKED (owner decision) |
| B. Architecture forks | 8 | OPEN |
| C. Designer's questions | 8 | OPEN, with proposed defaults |
| D. Working defaults | 37 | ASSUMED unless the owner objects |

## A. Resolved: cost and hosting envelope

**LOCKED by the Product Owner:** the one-time cost envelope is **≤ ₹2,000**, the customer pays for their own hosting, and hosting can be anywhere in the world. The stated reason is to keep it simple.

| Item | Decision |
|---|---|
| One-time cost envelope | ≤ ₹2,000. |
| Hosting cost | The customer pays for their own hosting. |
| Hosting location | Anywhere in the world, chosen by the customer. |
| Reason | Keep it simple. |

This decision sits behind the reference deployment (an existing Linux office PC or mini-PC, or an optional cloud VPS), the offline-capable install and upgrade bundle, and the LAN-first, no-paid-dependency direction.

## B. Open architecture forks

**Eight forks are still OPEN.** The proposed defaults below are recommendations for the Product Owner, not decisions in force. Each option needs a written choice before `docs/plan/03-architecture.md` is finalised.

| ID | Fork | Options considered | Proposed default (not decided) |
|---|---|---|---|
| B1 | Install medium | Linux + Docker offline bundle; VM appliance image; both; Windows office support. | Linux x86_64/arm64 + Docker with an offline-capable install and upgrade bundle. Keep a VM appliance image as a possible later option and do not promise native Windows support in the MVP. Reference hosts remain an existing office PC or mini-PC running Linux, or an optional cloud VPS. |
| B2 | Offline-first confirmation | Require offline operation; require internet; offline-capable install and upgrade only. | Confirm offline-first for the server: install, upgrade, and day-to-day operation work without internet on a LAN. Internet is optional for a public domain, Let's Encrypt, and the opt-out update check. This is not an offline browser or PWA client. |
| B3 | Offline update UX | CLI script only; UI upload of a bundle and one-click apply; both, staged. | Both, staged: v1 ships the upgrade script; later, an Admin uploads an offline update bundle and applies it in one click after a backup and confirmation. |
| B4 | Exposure default | LAN-only by default; public internet by default; LAN-first with public opt-in. | LAN-first. A public domain with Let's Encrypt is an explicit opt-in at install or later configuration. |
| B5 | Scale ceiling and peak concurrency | Single server up to 10K; lower ceiling with scale-out later; horizontal scale-out design now. | Single server up to 10,000 associates, vertical scaling first, validated by performance tests. Peak concurrency is unknown; the current concurrency figures (A11–A12 in section D) are assumptions to validate. |
| B6 | Floaters | One home team/site only; home team/site plus floating within a site; multi-site floating. | One home team and one home site per associate in v1. Cross-team or cross-site floating is a later extension. |
| B7 | Analyst as sole approver at 10K | Analyst can be the sole approver; Admin co-approval required; threshold-based approval. | Yes: no mandatory Admin second approval for operational approvals at 10K. Admin retains user, settings, and system administration authority. |
| B8 | SSO/OIDC | Local accounts only in v1; OIDC in v1; OIDC-ready in v1 with later enablement. | Defer OIDC. Local accounts only in v1, with extension points kept so OIDC can be added later. |

## C. Designer's eight questions

These questions come from the foundation contract draft. All are **OPEN**. The proposed defaults are recommendations for the Product Owner to accept, change, or reject.

| # | Question | Proposed default (not locked) |
|---|---|---|
| Q1 | When is a swap approved? | The target associate accepts, hard constraints are checked, then an Analyst approves. Auto-approval can be added later as a setting and is off by default. |
| Q2 | How do associates identify to ESS? | Work email plus password. The Admin distributes one-time invite links; there is no email delivery in v1. |
| Q3 | What is overtime? | Hours above contracted weekly hours by default, configurable per install; hours only, with no monetary calculation. |
| Q4 | What does scheduled vs. actual mean in the MVP? | Actuals are approved absence or time-off; otherwise the associate is treated as present as scheduled. Attendance import is post-MVP. |
| Q5 | What does fairness mean? | Weighted priority order: weekends → evening/night → total hours → overtime. Associates can see their own fairness statistics. |
| Q6 | What are the horizon and change-control rules? | A weekly schedule per site, published with a 2-week lead. ESS changes that touch published shifts become Analyst-reviewed requests. |
| Q7 | How does the update check behave? | On by default, Admin can opt out, version-only. |
| Q8 | Where do backups go? | Local disk with 7-day retention, with the backup path bind-mountable to a NAS. |

## D. Working defaults (ASSUMED)

These defaults came from earlier grilling. Every row is marked **ASSUMED**; confirm it, move it to LOCKED, or override it. If the Product Owner has already objected to one, record the replacement in the row and change its status.

### D1. Tenancy, organisation, and locale

| ID | Assumed default | Status |
|---|---|---|
| A1 | Single-tenant install; no tenant column in the schema. | ASSUMED |
| A2 | Organisation hierarchy is company → sites → teams. | ASSUMED |
| A3 | One team and one site per associate. | ASSUMED |
| A4 | No custom fields in v1. | ASSUMED |
| A5 | Holiday list is per site. | ASSUMED |
| A6 | English UI in v1; code and strings are i18n-ready. | ASSUMED |
| A7 | Week starts on Monday. | ASSUMED |
| A8 | 24-hour clock. | ASSUMED |

### D2. Access, policy, and configuration

| ID | Assumed default | Status |
|---|---|---|
| A9 | Three fixed roles (Admin, Analyst, ESS); the permission matrix is extensible in code but not editable in the UI in v1. | ASSUMED |
| A24 | Secrets live in `.env` with mode `600`. | ASSUMED |
| A26 | Config model: the install wizard produces a declarative config file; applying it is idempotent; the same config can be applied headless from a file. | ASSUMED |
| A27 | Customisation is settings-only in v1 (no plugins); branding is a setting. | ASSUMED |
| A28 | Policy knobs are editable by an Admin later, and every change is audited. | ASSUMED |
| A32 | No service accounts in v1. | ASSUMED |

### D3. Deployment, operations, and lifecycle

| ID | Assumed default | Status |
|---|---|---|
| A13 | A maintenance window per upgrade is acceptable. | ASSUMED |
| A18 | Supported hosts: Linux x86_64/arm64 with Docker; the installer may install Docker with consent. | ASSUMED |
| A19 | Docker is a hard requirement. | ASSUMED |
| A20 | Caddy auto-TLS: Let's Encrypt when a domain is configured, self-signed otherwise. | ASSUMED |
| A21 | Upgrade script in v1; an upgrade button in the UI comes later. | ASSUMED |
| A22 | Prebuilt images on GHCR with semantic-version tags; image signing comes later. | ASSUMED |
| A25 | Restore is CLI; the UI can trigger and download a backup. | ASSUMED |
| A29 | Install presets: Office (Mon–Fri), 24/7 shift ops, and Retail 7-day. | ASSUMED |
| A30 | Organisation ready in under 15 minutes; data imported within the first hour. | ASSUMED |
| A31 | The suite is the same application, with future modules flag-gated. | ASSUMED |
| A37 | Host disk encryption is used for data at rest. | ASSUMED |

### D4. Scale, performance, data, and telemetry

| ID | Assumed default | Status |
|---|---|---|
| A10 | Up to about 50 sites and 500 teams at 10,000 associates. | ASSUMED |
| A11 | Up to 20 power users concurrent. | ASSUMED |
| A12 | About 500 requests per minute during an ESS spike. | ASSUMED |
| A14 | Solver performance: site-week solve P95 ≤ 5 minutes; 4-week site plan ≤ 15–20 minutes. | ASSUMED |
| A15 | Keep 3 years of demand history (~8 million rows at 10K associates). | ASSUMED |
| A16 | Retention: audit forever, demand 3 years, schedules forever. | ASSUMED |
| A17 | CSV and XLSX uploads up to 50 MB. | ASSUMED |
| A23 | No outbound telemetry except the update check. | ASSUMED |
| A35 | Daily demand grain is team × role × shift block; schedule unit is site × ISO week. | ASSUMED |

### D5. Scheduling and solver

| ID | Assumed default | Status |
|---|---|---|
| A33 | The solver is deterministic. | ASSUMED |
| A34 | The solver runs in the worker container on the same VM. | ASSUMED |
| A36 | Stability is a soft constraint with high weight. | ASSUMED |

## E. Next steps

1. The Product Owner answers the 8 architecture forks in section B and confirms, changes, or rejects the proposed defaults in sections C and D.
2. Write `docs/plan/03-architecture.md` from those decisions.
3. Write feature contracts in `spec/features/<id>/contract.md`, starting with the foundation contract. The existing foundation draft is a DRAFT and planning input only; update it through the normal review process.
4. Begin build only after contract review and any required Tier-1 sign-off.

## Related open items

- The AI-in-Discord option (A, B, or C in [01-collaboration-plan.md](01-collaboration-plan.md)) is not selected.
- Resolved: Discord invite URL (https://discord.gg/mjJUwZjWEw) and Code of Conduct contact (srinu1354@gmail.com) are in place.
