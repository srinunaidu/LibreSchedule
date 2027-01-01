# OpenSchedule Marketing & SEO Plan

**Status:** Pre-alpha planning docs. OpenSchedule has **no released software** yet. All messaging must remain truthful and avoid promises, fake metrics, or testimonials.

## Product facts (source of truth)

| Field | Value |
|---|---|
| Canonical brand | **OpenSchedule** |
| Repo name (current) | `LibreSchedule` (`github.com/srinunaidu/LibreSchedule`) — **OPEN ITEM: reconcile repo/product naming** |
| License | Apache-2.0 |
| Stage | Pre-alpha, no released software |
| What it is | Self-hosted, open-source end-to-end workforce schedule generation suite for salaried associates on fixed shifts |
| Core modules | Demand forecasting, OR-Tools CP-SAT constraint-based schedule generation, Employee Self-Service (ESS), reporting, insights, admin/ops |
| Deployment | Single-tenant, single-VM Docker Compose; Linux + Docker; install target < 1 hour; offline-capable; LAN-first with optional public domain + TLS |
| Trust/constraints | No outbound telemetry; no paid external dependencies; one-time cost envelope ≤ ₹2,000 |
| Scale | 10–10,000 associates |
| Roles | Admin, Analyst, ESS |
| Out of MVP | Payroll/pay rates/tax, hourly flexible-shift optimization, HRIS connectors beyond files, mobile app, custom report builder, multi-tenancy, Manager role |
| Public portal | `https://openschedule.in` (`/`, `/signup`, `/signin`) |
| App host | `https://app.openschedule.in` |
| Stack (public surface) | React + TypeScript + Vite SPA |
| Community | GitHub Discussions; Discord `https://discord.gg/mjJUwZjWEw` |
| Canonical URL base | `PUBLIC_BASE_URL` configurable, default `https://openschedule.in` |

## Reading order

1. [01 — Positioning & Messaging](./01-positioning-and-messaging.md) — who it is for, what it is, and how to talk about it.
2. [02 — Keyword & SEO Plan](./02-keyword-and-seo-plan.md) — search intent, keyword clusters, page mapping, on-page/structured-data/indexability rules.
3. [03 — Content Plan](./03-content-plan.md) — pillar/cluster content mapped to the roadmap (v0.1–v1.0).
4. [04 — Technical SEO Checklist](./04-technical-seo-checklist.md) — implementation status and remaining technical actions.
5. [05 — Launch & Distribution Plan](./05-launch-and-distribution-plan.md) — channels, phased launch, ready-to-paste drafts, owner actions.
6. [06 — Measurement & KPIs](./06-measurement-and-kpis.md) — KPI tree, tooling, UTM conventions, reporting cadence, optional portal analytics.
7. [07 — SEO Deploy & Verification Checklist](./07-deploy-verification.md) — DNS/TLS, host Caddy, Docker prerender build, prod curl checks, owner actions.

## How to use these docs

- Treat this folder as the marketing source of truth until product/repo naming is reconciled.
- Every public claim must map to a fact in the table above or to shipped, verifiable behavior.
- Mark assumptions as `OPEN ITEM` or `OWNER ACTION`; do not silently invent details.
- When a feature ships, update the relevant doc and the checklist status in the same PR.
