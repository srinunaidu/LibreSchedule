# Project brief

**Status:** planning input. This document summarises owner decisions and working proposals. Items marked PROPOSED are not final; open questions are tracked in [02-open-decisions.md](02-open-decisions.md).

## Mission

LibreSchedule is a self-hosted, open-source, end-to-end workforce schedule generation suite for salaried associates on fixed shifts. It combines demand forecasting, constraint-based schedule generation, employee self-service, reporting, insights, and admin in one install. The goal is a system a small team can install, configure, and run without paid external services, while keeping payroll out of the MVP.

## Repository and ownership

| Field | Value |
|---|---|
| Repository | https://github.com/srinunaidu/LibreSchedule |
| GitHub slug | `srinunaidu/LibreSchedule` |
| Repository owner handle | `@srinunaidu` |
| Default branch | `main` |
| Visibility | Public |
| License | Apache-2.0 |
| Product Owner | The human project owner |
| Builders | Product Owner and AI agent builders |

## Scope

### In the MVP

| Module | Covers |
|---|---|
| Foundation | Sites, teams, job roles, skills, shift blocks, shift templates, fixed shift patterns, availability, time-off, and audit. |
| Import wizard | CSV and XLSX import: map → validate → dry-run → commit. |
| Demand and forecasting | Daily demand per team × job role × shift block; seasonality and trend; overrides; accuracy. |
| Scheduling engine | OR-Tools CP-SAT; draft → edit → publish; constraints for coverage, availability, time-off, skills, max hours, max consecutive days, fairness, and stability. |
| ESS | My schedule, availability, time-off, swaps, and in-app notifications. |
| Reporting | Coverage, fill rate, absences, hours and overtime hours only, and scheduled vs. actual. |
| Insights | Forecast accuracy, variability, fairness, trends, and alerts. |
| Admin and ops | Users, settings, backup and restore, and update check. |

### Out of the MVP

- Payroll, pay rates, and tax.
- Hourly flexible-shift optimization.
- HRIS connectors beyond files.
- Mobile app.
- Custom report builder.
- Multi-tenancy.
- Manager role (the permission model remains extensible).

**Future suite direction (not in MVP):** time and attendance and payroll as flag-gated modules in the same application.

## Locked technical decisions

| Area | Decision |
|---|---|
| Delivery shape | Single-VM Docker Compose. |
| Tenancy | One install = one company (single-tenant). |
| Backend | Python, FastAPI, SQLAlchemy 2, and Alembic. |
| Frontend | React, TypeScript, and Vite. |
| Database | PostgreSQL. |
| Scheduling | OR-Tools CP-SAT. |
| Forecasting | numpy. |
| Background work | No Redis; Postgres-backed job queue. |
| Roles | Admin, Analyst, and ESS. |
| Scale target | 10–10,000 associates. |
| Install goal | Under 1 hour. |

## Cost and hosting envelope

Owner decision, resolved to keep the product simple:

- **One-time cost envelope: ≤ ₹2,000.**
- The customer pays for their own hosting.
- The customer chooses where in the world to host it.
- Reference deployment: an existing office PC or mini-PC running Linux and Docker, or an optional cloud VPS.
- Offline-capable install and upgrade bundle.
- LAN-first, with an optional public domain and Let's Encrypt.
- No telemetry and no paid external dependencies.

## Sizing profiles (PROPOSED)

| Profile | Associates | Suggested starting resources |
|---|---|---|
| Micro | 10–100 | 2 vCPU / 4 GB RAM / 40 GB disk |
| Small | 100–1,000 | 2–4 vCPU / 4–8 GB RAM / 80 GB disk |
| Large | 1,000–10,000 | 8–16 vCPU / 32 GB RAM / 200 GB disk |

These profiles are a proposed starting point. Vertical scaling first and a single server up to 10,000 associates are also proposed; both need confirmation and performance validation.

## Reference architecture direction (PROPOSED)

This is direction, not a final architecture. It will be settled in `docs/plan/03-architecture.md` after the open forks are decided.

- Containers: `postgres`, `api`, `worker`, `web` (Caddy), plus a one-shot `migrate`.
- PostgreSQL is the only stateful store.
- Cookie sessions with CSRF protection.
- Code-defined RBAC permission matrix.
- Postgres-backed job queue using `FOR UPDATE SKIP LOCKED`.
- Backup and restore scripts.
- Version-only update check.

## Draft foundation contract

`spec/features/foundation/contract.md` is a **designer draft** for the foundation module. As of this writing it contains 25 architecture decisions, 37 entities, 25 acceptance criteria, and 20 build slices.

**Status: DRAFT, unapproved, planning input only.** It has not been validated or approved. Read it as a proposal, not a build commitment; confirmed owner decisions inside it are marked as locked, and everything else remains open for review.
