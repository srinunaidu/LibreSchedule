# 05 — Launch & Distribution Plan

**Status:** Pre-alpha, no released software. Every announcement must be truthful about stage. No spam.

## 1) Channels & goals

| Channel | Goal | When | Notes |
|---|---|---|---|
| GitHub (repo, README, Releases, Discussions) | Primary home; credibility; contributors | Now → ongoing | Treat README as landing page. |
| Discord (`https://discord.gg/mjJUwZjWEw`) | Community discussion/support | Now → ongoing | Modest expectations; be present. |
| `openschedule.in` portal | Public explainer + signup/request-access | Now → ongoing | Canonical public URL. |
| Docs site | Install/adopt/operate | v0.1+ (when real) | OPEN ITEM: platform choice. |
| Reddit (`r/selfhosted`, `r/opensource`, `r/sysadmin`) | Reach target operators | Pre-launch/v0.1+ carefully | Etiquette first; no spam. |
| Hacker News (Show HN) | Technical/early-adopter feedback | v0.1 or v0.3 (when demo/installable) | Only when there's something to try/read. |
| Product Hunt | Launch visibility | **v1.0 only** | Do not launch pre-alpha/vaporware. |
| dev.to / Hashnode | Technical explainers | v0.2+ | Canonical URL back to openschedule.in. |
| LinkedIn | Founder/project updates | Milestones | Factual, operator-focused. |

## 2) GitHub repo metadata (OWNER ACTION: apply in GitHub settings)

**Ready-to-paste description (≤ 350 chars):**

```text
OpenSchedule: self-hosted, open-source workforce schedule generation for salaried associates on fixed shifts. Demand forecasting + OR-Tools CP-SAT scheduling + ESS + reporting. Single-VM Docker Compose, offline-capable, no telemetry. Pre-alpha.
```

**Topics (ready-to-paste list):**

```text
workforce-scheduling
employee-scheduling
shift-scheduling
staff-scheduling
scheduling
rostering
workforce-management
demand-forecasting
or-tools
cp-sat
constraint-programming
self-hosted
docker-compose
open-source
fastapi
react
typescript
operations
```

**OWNER ACTION:** confirm repo rename strategy (LibreSchedule → OpenSchedule?) and set GitHub "Website" to `https://openschedule.in`. Reconcile naming (OPEN ITEM).

**Social preview (OWNER ACTION):** upload the branded 1200×630 `frontend/public/og-image.png` in GitHub → Settings → General → Social preview. Verify link previews on GitHub, Discord, X, and LinkedIn after deploy.

## 3) README-as-landing checklist

- [ ] Clear name: OpenSchedule (note repo name if different; OPEN ITEM).
- [ ] One-line value prop (self-hosted, open-source, fixed-shift salaried associates).
- [ ] Pre-alpha status banner (no released software yet).
- [ ] What it is / who it's for (ICP).
- [ ] Core modules (forecasting, CP-SAT scheduling, ESS, reporting, insights, admin/ops).
- [ ] Deployment model (single-VM Docker Compose, Linux+Docker, <1h install target, offline-capable, LAN-first, optional TLS).
- [ ] Trust facts (no outbound telemetry, no paid external dependencies, ≤ ₹2,000 one-time cost envelope).
- [ ] Scale/roles (10–10,000; Admin/Analyst/ESS).
- [ ] Out-of-MVP list (payroll, hourly flexible-shift, HRIS connectors beyond files, mobile app, custom report builder, multi-tenancy, Manager role).
- [ ] Quick start (only when real; until then, "coming in v0.1").
- [ ] Roadmap link (v0.1–v1.0).
- [ ] Contributing guide + license (Apache-2.0).
- [ ] Community links (GitHub Discussions, Discord).
- [ ] Link to `https://openschedule.in`.
- [ ] Screenshot/demo GIF only when real (no mockups presented as product). OWNER ACTION.

## 4) Docs site

- **OPEN ITEM:** choose platform (Docusaurus, MkDocs Material, or plain `docs/` in repo). Prefer low-maintenance option for small team.
- **URL:** `https://openschedule.in/docs` or dedicated subdomain (decide before v0.2). Keep canonical consistent.
- **Minimum content (v0.1):** overview, architecture, install, config, backup/restore, FAQ.
- **Rule:** docs must match shipped behavior; mark planned features clearly.

## 5) Awesome-list / directory targets (OWNER ACTION: submit when relevant)

Submit only when there is a real repo/install or meaningful public artifact. Be transparent about pre-alpha.

| Category / list type | Why fit | Timing |
|---|---|---|
| Awesome Self-Hosted | Self-hosted, Docker Compose, no telemetry | When installable (v0.1+) |
| Awesome Docker / Docker Compose examples | Single-VM Compose deployment | When Compose is published |
| Awesome Operations / SRE tools (if relevant) | Ops scheduling | When stable |
| OR-Tools / constraint programming showcases | CP-SAT scheduling use case | After v0.3 |
| Open-source HR/workforce lists (curated) | Category fit | When usable |

**OWNER ACTION:** verify each list's submission rules and acceptance criteria before PR.

## 6) Reddit plan (etiquette, no spam)

**Rules:**
- Read each subreddit's rules before posting; follow self-promo limits.
- Lead with the problem and technical details, not marketing.
- Be explicit: pre-alpha, no released software (or state exact version when released).
- Engage in comments honestly; do not astroturf.
- Post as a human contributor, not a brand blast.

| Subreddit | Angle | Timing |
|---|---|---|
| `r/selfhosted` | Self-hosted, Docker Compose, no telemetry, offline/LAN-first, fixed-shift scheduling | v0.1 (installable) or earlier as "building in public" if rules allow |
| `r/opensource` | Apache-2.0 project, community, roadmap, contribution areas | v0.1+ |
| `r/sysadmin` | Ops problem (fixed-shift rostering), single-VM deployment, no paid deps | Only when useful/installed; be very careful with rules |

**OWNER ACTION:** confirm account standing/karma and subreddit rules before posting.

## 7) Hacker News (Show HN)

- **Timing:** when there is something concrete to try (v0.1 installable) or a strong technical write-up (v0.3 CP-SAT). Do not post vaporware.
- **Format:** "Show HN: OpenSchedule – self-hosted, open-source fixed-shift scheduling (pre-alpha / v0.x)"
- **Be ready to answer:** why not spreadsheets/SaaS, how CP-SAT is used, what "no telemetry" means, what's not built yet, deployment details.

## 8) Product Hunt

- **Timing:** v1.0 only (hardened, installable, documented).
- **Prereqs:** working install, docs, demo/screenshots, clear pricing/cost story (open source), maker readiness for comments.
- **OWNER ACTION:** plan assets and hunter/maker strategy near v1.0.

## 9) dev.to / Hashnode / LinkedIn

| Channel | Content | Timing |
|---|---|---|
| dev.to / Hashnode | Technical explainers: CP-SAT for rostering, Docker Compose single-VM deploy, demand-forecast-to-schedule pipeline. Set canonical URL to openschedule.in. | v0.2+ (when real) |
| LinkedIn | Milestone updates (v0.1 released, architecture notes, lessons). Factual, no hype. | Milestones |
| GitHub Discussions | Release notes, design questions, RFCs | Ongoing |

## 10) Phased plan (mapped to roadmap)

### Pre-launch (now — v0.1 foundation)
- Finalize brand/name decision (OPEN ITEM).
- Apply GitHub repo metadata + README-as-landing. (OWNER ACTION)
- Publish truthful portal landing on `openschedule.in` (pre-alpha). (OWNER ACTION)
- Set up GSC/Bing; verify noindex on app/QA. (OWNER ACTION)
- Open GitHub Discussions categories; pin roadmap/status.
- Post occasional build-in-public updates in Discord.

### Launch: v0.1 (foundation/installable)
- Publish install docs + v0.1 release notes.
- Post to Discord + GitHub Discussions.
- Consider `r/selfhosted` / `r/opensource` if rules allow and artifact is real.
- Optional Show HN only if installable/demoable.

### Growth: v0.2–v0.5
- Release notes per version.
- Technical explainer per major capability (forecasting v0.2, CP-SAT v0.3, ESS v0.4, reporting v0.5).
- Submit to relevant awesome-lists once installable/stable.
- dev.to/Hashnode posts for CP-SAT and deployment.

### v1.0 hardened
- Full docs + install/backup/security pages.
- Show HN (if not done) and Product Hunt launch.
- LinkedIn/dev.to announcement.
- "Self-hosted vs SaaS" comparison page live.

## 11) Launch checklist (per release/milestone)

- [ ] Claim is truthful for the shipped version (no unreleased features).
- [ ] README/portal/docs updated.
- [ ] Release notes published (GitHub).
- [ ] Canonical URL works; OG preview looks correct.
- [ ] Noindex verified on app/QA.
- [ ] GitHub Discussions announcement posted.
- [ ] Discord announcement posted.
- [ ] UTM links used for campaign posts (see 06-measurement-and-kpis.md).
- [ ] OWNER ACTION: designated person monitors replies for 24–48h.
- [ ] Roll back/edit messaging if errors found.

## 12) Draft posts (truthful, pre-alpha)

> **Use only when appropriate (e.g., building-in-public / early feedback). Do not present as a released product. OWNER ACTION: review and post manually.**

### Draft: Hacker News (Show HN / early feedback)

**Title:** `Show HN: OpenSchedule – open-source, self-hosted workforce scheduling for fixed shifts (pre-alpha)`

**Body:**
```text
Hi HN — I'm building OpenSchedule (repo currently named LibreSchedule), an open-source (Apache-2.0) workforce scheduling suite for salaried associates on fixed shifts.

Scope (planned): demand forecasting, constraint-based schedule generation using OR-Tools CP-SAT, employee self-service, reporting/insights, and admin/ops. Target deployment is a single-VM Docker Compose setup (Linux + Docker), LAN-first/offline-capable, with no outbound telemetry and no paid external dependencies.

Status: pre-alpha, no released software yet. I'm sharing early to get feedback on the problem framing and deployment/ops constraints (single-tenant, 10–10k associates, fixed shifts only; no payroll, no hourly flexible-shift optimization, no HRIS connectors beyond files in MVP).

Repo: https://github.com/srinunaidu/LibreSchedule
Portal: https://openschedule.in
Discord: https://discord.gg/mjJUwZjWEw

I’d appreciate feedback on: (1) the fixed-shift/salaried scope, (2) CP-SAT constraints you’d expect first, and (3) self-hosted deployment concerns.
```

### Draft: Reddit (r/selfhosted) — building in public / early feedback

**Title:** `Building an open-source, self-hosted fixed-shift scheduling tool (Docker Compose, no telemetry) — pre-alpha, looking for feedback`

**Body:**
```text
I'm working on OpenSchedule (Apache-2.0), a self-hosted workforce schedule generation suite aimed at salaried associates on fixed shifts. It's pre-alpha with no released software yet, so this is an early feedback post, not a launch.

Planned stack/deployment: single-VM Docker Compose on Linux, install target under 1 hour, offline-capable/LAN-first with optional public domain + TLS. No outbound telemetry and no paid external dependencies.

Planned scope: demand forecasting, OR-Tools CP-SAT constraint-based schedule generation, employee self-service (web), reporting/insights, admin/ops. Scale target 10–10,000 associates. MVP explicitly does not include payroll, hourly flexible-shift optimization, HRIS connectors beyond files, mobile app, custom report builder, or multi-tenancy.

Repo (currently named LibreSchedule): https://github.com/srinunaidu/LibreSchedule
Project page: https://openschedule.in

If you run fixed-shift schedules, what would make a self-hosted tool actually usable for you (import formats, constraints, backup/restore, auth/SSO expectations, etc.)?
```

**OWNER ACTION:** before posting, confirm subreddit rules on project/showcase posts and adjust tone to the community's norms.
