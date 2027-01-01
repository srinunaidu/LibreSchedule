# 01 — Positioning & Messaging

**Status:** Pre-alpha. Use only verified facts. Do not claim released software, customer outcomes, or testimonials.

## 1) ICP (Ideal Customer Profile)

| Attribute | Definition |
|---|---|
| Primary buyer/operator | Operations leaders responsible for staffing coverage for salaried associates on fixed shifts |
| Organization size | 10–10,000 associates (single-tenant deployment) |
| Operating model | Fixed shifts, salaried associates; schedule generation driven by demand/coverage needs |
| Environment | Teams that can run Linux + Docker on a single VM; LAN-first or optionally exposed with a public domain + TLS |
| Constraints | Wants predictable cost (≤ ₹2,000 one-time envelope), no paid external dependencies, no outbound telemetry, offline-capable operation |
| Technical readiness | Can install and operate Docker Compose; comfortable with file-based imports (no HRIS connector required for MVP) |

**Not a fit (current stage):** teams needing payroll/pay rates/tax, hourly flexible-shift optimization, HRIS connectors beyond files, mobile app, custom report builder, multi-tenancy, or a Manager role.

## 2) Personas

| Persona | Role in product | Goals | Pains | What they need to hear |
|---|---|---|---|---|
| Operations/Admin | **Admin** | Set up the system, manage users/ops, keep scheduling running reliably | Tool sprawl, opaque SaaS costs, dependency on vendor uptime | Self-hosted, single-VM Docker Compose, install target < 1 hour, no outbound telemetry |
| Workforce Analyst/Planner | **Analyst** | Forecast demand and generate feasible schedules that respect constraints | Spreadsheet fragility, manual constraint juggling, slow replanning | Demand forecasting + OR-Tools CP-SAT constraint-based schedule generation; handles 10–10,000 associates |
| Associate | **ESS** (Employee Self-Service) | See their schedule and relevant workforce information | No clear self-serve access; schedules shared via ad hoc channels | Simple ESS for schedule access (within MVP scope); no mobile app in MVP (web access) |

## 3) Problem

Teams scheduling salaried associates on fixed shifts often rely on spreadsheets or generic tools that are not built for constraint-based schedule generation. Common consequences (problem framing, not customer claims):

- Manual schedule building is slow and error-prone as headcount and constraints grow.
- Forecasting demand and turning it into a feasible schedule are disconnected steps.
- SaaS schedulers can introduce recurring cost, external dependencies, and data leaving the environment.
- Many teams need a system that runs on their own infrastructure, including offline/LAN-first setups.

## 4) Positioning statement

For operations teams that schedule salaried associates on fixed shifts, **OpenSchedule** is a self-hosted, open-source workforce schedule generation suite that combines demand forecasting, constraint-based scheduling (OR-Tools CP-SAT), and employee self-service in one Docker Compose deployment. Unlike spreadsheets or hosted SaaS schedulers, OpenSchedule runs on your own Linux VM, works offline, sends no outbound telemetry, and has no paid external dependencies.

## 5) Value proposition

**One-line:** Self-hosted, open-source workforce scheduling for fixed-shift salaried teams — forecast demand, generate constraint-based schedules, and give associates self-service, on your own infrastructure.

**Short (≈50 words):** OpenSchedule is an open-source, self-hosted workforce schedule generation suite for salaried associates on fixed shifts. It brings demand forecasting, OR-Tools CP-SAT scheduling, ESS, reporting, and admin/ops into a single Docker Compose deployment. No outbound telemetry, no paid external dependencies, offline-capable, and designed for a < 1 hour install.

## 6) Messaging pillars (proof points = facts only)

| Pillar | Message | Proof points (facts) |
|---|---|---|
| 1. End-to-end scheduling suite | Go from demand to published schedule in one system. | Modules: demand forecasting, OR-Tools CP-SAT constraint-based schedule generation, ESS, reporting, insights, admin/ops. Roles: Admin, Analyst, ESS. |
| 2. Self-hosted & in your control | Run it on infrastructure you own. | Single-tenant, single-VM Docker Compose; Linux + Docker; LAN-first with optional public domain + TLS; offline-capable. |
| 3. Private by default | Your scheduling data stays in your environment. | No outbound telemetry; no paid external dependencies. (Note: do not claim "compliant/certified"; state the architectural facts.) |
| 4. Practical to operate | Built for straightforward deployment. | Install target < 1 hour; one-time cost envelope ≤ ₹2,000; single-VM Docker Compose. |
| 5. Open source, Apache-2.0 | Inspect, adapt, and self-host the code. | Apache-2.0 license; source at `github.com/srinunaidu/LibreSchedule` (OPEN ITEM: naming reconciliation); community via GitHub Discussions and Discord. |
| 6. Built for real fixed-shift scale | Designed for salaried fixed-shift operations, not generic gig shifts. | Salaried associates on fixed shifts; scale 10–10,000 associates; OR-Tools CP-SAT constraint-based generation. Out of MVP: hourly flexible-shift optimization. |

## 7) Tone of voice

- **Truthful / pre-alpha honest:** say "pre-alpha", "no released software", "planned/in progress" where applicable.
- **Practical and specific:** prefer concrete facts (Docker Compose, CP-SAT, no telemetry) over adjectives.
- **Operator-friendly:** written for ops/admin/analyst personas, not only developers.
- **Calm, not hype:** no "revolutionary", no fake urgency, no unverified ROI claims.
- **Open-source plainspoken:** welcoming to contributors; clear about what's in/out of MVP.

## 8) Differentiators

### vs. Spreadsheets

| Spreadsheets | OpenSchedule (planned/designed) |
|---|---|
| Manual constraint handling; easy to break formulas | Constraint-based schedule generation using OR-Tools CP-SAT |
| Forecasting and scheduling are separate, manual steps | Demand forecasting and schedule generation in one suite |
| Sharing via files/chat; no role-based self-service | ESS role for associate access; Admin/Analyst/ESS roles |
| Hard to audit/standardize as headcount grows | Purpose-built workflow for 10–10,000 associates on fixed shifts |
| Data lives in scattered files | Single deployed system on your own VM (single-tenant) |

*Note: frame as design goals where not yet released; do not claim measured time savings.*

### vs. Hosted SaaS schedulers (generic: Deputy, When I Work, Homebase, HotSchedules)

| Generic SaaS schedulers | OpenSchedule |
|---|---|
| Hosted by vendor; data processed on vendor infrastructure | Self-hosted on your own Linux VM (Docker Compose); LAN-first/offline-capable |
| Typically subscription pricing (varies by vendor/plan; **do not fabricate pricing**) | Apache-2.0 open source; no paid external dependencies; one-time cost envelope ≤ ₹2,000 (infra/ops cost still applies) |
| May require internet/external services | Offline-capable; no outbound telemetry |
| Often optimized for hourly/flexible shift workflows | Purpose-built for salaried associates on fixed shifts (hourly flexible-shift optimization out of MVP) |
| Feature bundles set by vendor | Open-source codebase you can inspect and self-host; roadmap is public |

*Competitor note: names listed as market category examples only. No feature/pricing parity claims. Verify any competitor-specific claim before publishing.*

## 9) "Why self-hosted + open source"

- **Data control:** schedules and workforce data stay in your environment; no outbound telemetry.
- **Deploy where you work:** LAN-first for internal networks; optional public domain + TLS when needed.
- **Offline-capable:** continues to operate without required external services.
- **Predictable dependencies/cost:** no paid external dependencies; one-time cost envelope ≤ ₹2,000; runs on a single VM.
- **Inspectable & adaptable:** Apache-2.0 source can be audited, extended, and self-hosted.
- **No vendor lock-in posture:** standard deployment (Linux + Docker Compose) and file-based imports.

## 10) Messaging guardrails

- Always include pre-alpha/no released software context on external announcements.
- Do not mention payroll, hourly flexible-shift optimization, HRIS connectors (beyond files), mobile app, custom report builder, multi-tenancy, or Manager role as available.
- Use "OpenSchedule" as the product name; note repo name `LibreSchedule` only where relevant with the OPEN ITEM.
- Do not make compliance/certification claims (no SOC2/HIPAA/GDPR claims).
- Do not publish fabricated numbers, customer logos, or testimonials.
