# 03 — Content Plan

**Status:** Pre-alpha. Small team, realistic cadence. Publish only what is true for the current stage.

## 1) Principles

- **Truthful staging:** label content as "planned / in development / available" to match roadmap status.
- **Small-team realistic:** 1–2 solid pieces per month max; prioritize evergreen pages over volume.
- **Roadmap-mapped:** content tracks what the product actually delivers (v0.1–v1.0).
- **No fluff:** every piece must answer a real operator/deployer question.
- **Reuse:** one pillar piece can yield a README section, a doc page, and a short community post.

## 2) Pillars & clusters

| Pillar | Cluster topics | Primary persona | Funnel stage |
|---|---|---|---|
| P1. Self-hosted workforce scheduling | What it is, who it's for, self-hosted vs SaaS, LAN-first/offline | Ops/Admin | Awareness / consideration |
| P2. Demand forecasting → schedule | Forecasting basics for fixed shifts, demand-to-roster workflow | Analyst | Consideration |
| P3. Constraint-based scheduling | CP-SAT/constraints explained for operators, why constraints beat manual rosters | Analyst/Admin | Consideration / technical |
| P4. Deploy & operate | Docker Compose install, config, backup/restore, upgrades, offline/LAN/TLS | Admin/Ops | Adoption / retention |
| P5. Open-source project | Roadmap, contributing, architecture decisions, release notes | Contributors/Admin | Community |
| P6. Employee self-service | What ESS covers (and doesn't), how associates access schedules | Admin/ESS | Consideration |

## 3) Content formats

| Format | Use | Channel |
|---|---|---|
| Landing/feature pages | Keyword-targeted evergreen pages | `openschedule.in` |
| Docs / how-to guides | Installation, config, operations | Docs site / `docs/` in repo |
| Technical explainers | CP-SAT, forecasting, architecture | Blog/docs + dev.to/Hashnode |
| Comparison pages | Spreadsheets alternative, self-hosted vs SaaS (generic) | `openschedule.in` |
| Release notes / changelog | What shipped per version | GitHub Releases + docs |
| Short community posts | Launch/update announcements | Discord, GitHub Discussions, Reddit/HN (when appropriate) |
| README / repo docs | Primary GitHub landing | GitHub |

## 4) Phased calendar (mapped to roadmap)

### Phase 0 — v0.1 Foundation (pre-release / foundation)

**Goal:** establish the public footprint and problem framing. No "download now" claims.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 0.1 | Portal landing copy (problem + positioning + CTA) | Landing page | P1 | self-hosted open source employee scheduling software | Can publish now (truthful pre-alpha) |
| 0.2 | README as landing (what/why/roadmap/status) | GitHub README | P1,P5 | open source workforce scheduling suite | Can publish now |
| 0.3 | "Why self-hosted scheduling for fixed-shift teams" | Explainer/blog | P1 | self hosted employee scheduling software | Pre-release ok (problem/approach) |
| 0.4 | "Replacing spreadsheet rosters: what breaks first" | Comparison page | P1 | spreadsheet alternative for employee scheduling | Pre-release ok |
| 0.5 | FAQ block (pre-alpha, deployment model, telemetry, scope) | Landing/FAQ | P1 | openschedule questions | Can publish now |

### Phase 1 — v0.2 Import + Forecast

**Goal:** document the first real workflow; capture forecasting intent.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 1.1 | "How demand forecasting fits fixed-shift scheduling" | Explainer | P2 | workforce demand forecasting for scheduling | Publish when v0.2 ships |
| 1.2 | Import data guide (file-based inputs) | Docs/how-to | P4 | import workforce data scheduling | Publish when v0.2 ships |
| 1.3 | v0.2 release notes | Changelog | P5 | openschedule release notes | Publish on release |
| 1.4 | "From forecast to staffing plan" (worked example with sample data) | Tutorial | P2 | demand forecasting to roster | Publish when v0.2 ships; use sample data, no fake customers |

### Phase 2 — v0.3 Scheduling

**Goal:** own the constraint-based scheduling angle.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 2.1 | "Constraint-based scheduling with OR-Tools CP-SAT" (operator-friendly) | Technical explainer | P3 | constraint based employee scheduling | Publish when v0.3 ships |
| 2.2 | Schedule generation guide | Docs/how-to | P3,P4 | generate employee schedule constraints | Publish when v0.3 ships |
| 2.3 | "Fixed-shift vs flexible-shift scheduling: what OpenSchedule covers" | Explainer | P1,P3 | fixed shift scheduling software | Publish when v0.3 ships (clarifies scope) |
| 2.4 | v0.3 release notes | Changelog | P5 | — | Publish on release |

### Phase 3 — v0.4 ESS

**Goal:** complete the end-to-end story; speak to associate-facing value.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 3.1 | Employee Self-Service overview (web, roles) | Feature page/docs | P6 | employee self service schedule | Publish when v0.4 ships |
| 3.2 | Admin/Analyst/ESS roles & permissions guide | Docs | P4,P6 | workforce scheduling roles admin analyst | Publish when v0.4 ships |
| 3.3 | v0.4 release notes | Changelog | P5 | — | Publish on release |

### Phase 4 — v0.5 Reporting

**Goal:** show operational visibility; support evaluation.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 4.1 | Reporting & insights overview | Feature page/docs | P2,P3 | workforce scheduling reporting insights | Publish when v0.5 ships |
| 4.2 | "Running OpenSchedule on a single VM" (ops guide) | Docs/how-to | P4 | deploy employee scheduling docker compose single vm | Publish when v0.5 stable |
| 4.3 | v0.5 release notes | Changelog | P5 | — | Publish on release |

### Phase 5 — v1.0 Hardened

**Goal:** launch-ready content for a credible v1.0 announcement.

| # | Piece | Format | Pillar | Target cluster/keyword | Status gate |
|---|---|---|---|---|---|
| 5.1 | Install guide (<1 hour) with verified steps | Docs/how-to | P4 | self host scheduling app docker compose | Publish at v1.0; must be tested |
| 5.2 | Backup/restore & upgrade guide | Docs | P4 | — | Publish at v1.0 |
| 5.3 | Security & privacy model (no telemetry, offline, LAN-first) | Docs page | P1,P4 | employee scheduling software no telemetry | Publish at v1.0; factual only |
| 5.4 | "Self-hosted vs SaaS scheduling" (generic) comparison | Comparison page | P1 | self hosted vs saas employee scheduling | Publish at v1.0 |
| 5.5 | v1.0 announcement post | Blog + community | P5 | — | Publish on release |
| 5.6 | FAQ (expanded, based on real questions) | FAQ page | P1 | — | Publish at v1.0 |

## 5) Distribution per piece (default)

- Publish on canonical site/docs first.
- Share to GitHub Discussions (announcement category) for releases/major pieces.
- Share to Discord #announcements (short summary + link).
- Syndicate selected technical explainers to dev.to/Hashnode with canonical URL pointing to `openschedule.in`.
- Repurpose as LinkedIn post (founder/project voice) — factual, no hype.

## 6) Small-team cadence

| Stage | Cadence | Who (OWNER ACTION to assign) |
|---|---|---|
| Pre-release (now–v0.1) | 1 piece/month + README/landing upkeep | OWNER ACTION: assign owner |
| Active releases (v0.2–v0.5) | 1 release note + 1 how-to/explainer per release | OWNER ACTION: assign owner |
| v1.0 | Launch bundle (install, security, comparison, announcement) | OWNER ACTION: assign owner |

## 7) Content backlog (opportunistic)

- "How we model fixed-shift constraints with CP-SAT" (deep technical, post-v0.3).
- "Offline-capable workforce scheduling on a LAN" (post-v0.1 deploy proof).
- "What 'no outbound telemetry' means in practice" (post-v1.0).
- Community-contributed deployment examples (only when verified).

**OPEN ITEM:** decide docs site platform (Docusaurus/MkDocs/plain repo docs) and URL structure before v0.2.
