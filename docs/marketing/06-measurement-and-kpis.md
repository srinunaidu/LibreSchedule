# 06 — Measurement & KPIs

**Status:** Pre-alpha. Defines what to measure and how. **Goals are targets, not promises.** No fabricated baselines.

## 1) Measurement principles

- **Truthful funnel:** measure real actions (impressions, clicks, signups, stars) — not vanity claims.
- **Privacy-respecting:** product has **no outbound telemetry**. Any analytics applies only to the **public portal site** (`openschedule.in`) and must be disclosed.
- **Minimal tooling:** small team; prefer a few reliable signals over complex dashboards.
- **Comparable over time:** use consistent UTM conventions and a fixed reporting cadence.
- **No fake targets:** set directional goals after baseline exists; until then record "baseline TBD".

## 2) KPI tree

```text
Awareness
├─ Search impressions (GSC/Bing) — branded + non-branded
├─ Search clicks (GSC/Bing) — by query/page
├─ Referral visits to openschedule.in (by source/UTM)
└─ GitHub repo views / unique visitors

Interest / Engagement
├─ Portal CTA clicks (GitHub, Discord, Docs, Signup)
├─ Avg. engagement time / pages per visit (public site only)
├─ GitHub stars
├─ GitHub forks
├─ GitHub clones / unique cloners
└─ Discord joins / active members (high-level)

Intent / Conversion
├─ Signup / access requests submitted (/signup)
├─ Signup requests by source (UTM)
└─ Contact / discussion starters (GitHub Discussions, Discord intros)

Activation (post-release, when software exists)
├─ Docs/install page visits
├─ Release downloads / container pulls (if published) — TBD
└─ Verified installs / "it worked" feedback (manual, opt-in) — TBD

Quality / Retention (post-release)
├─ GitHub issues opened/closed (signal, not a goal to maximize)
├─ Repeat contributors
└─ Returning docs users
```

## 3) KPI definitions

| KPI | Definition | Source | Cadence |
|---|---|---|---|
| Search impressions | Times portal pages shown in search results | Google Search Console, Bing Webmaster Tools | Weekly / monthly |
| Search clicks | Clicks from search results to portal | GSC, Bing | Weekly / monthly |
| CTR (search) | Clicks / impressions by query/page | GSC, Bing | Monthly |
| Avg position | Mean ranking for tracked queries/pages | GSC, Bing | Monthly |
| Referral visits | Sessions/visits to public portal by source/medium/campaign | Privacy-friendly analytics (public site only) | Weekly / monthly |
| CTA clicks | Clicks on GitHub/Discord/Docs/Signup links | Privacy-friendly analytics events (public site only) | Weekly |
| Signup requests | Submitted access/signup requests | Portal backend/form store (OWNER ACTION: define system) | Weekly |
| Approved requests | Requests approved by owner | Manual/admin record (OWNER ACTION) | Weekly |
| Approval rate | Approved / submitted (contextual; not a vanity target) | Manual/admin record | Monthly |
| GitHub stars | Repo stars total and delta | GitHub | Weekly / monthly |
| GitHub forks | Repo forks total and delta | GitHub | Monthly |
| GitHub clones | Clones / unique cloners (14-day GitHub window) | GitHub Insights | Weekly (capture regularly; window rolls) |
| GitHub views | Views / unique visitors (14-day window) | GitHub Insights | Weekly (capture regularly) |
| Discord joins | New joins/members (high-level) | Discord server insights | Monthly |
| Docs visits | Visits to install/docs pages | Analytics (public site) / docs platform | Monthly (post-v0.1) |

## 4) Tooling

| Tool | Purpose | Scope / privacy note |
|---|---|---|
| Google Search Console | Search impressions/clicks/queries/index coverage | Public portal property only (`openschedule.in`). OWNER ACTION: verify property. |
| Bing Webmaster Tools | Bing search performance/indexing | Public portal property only. OWNER ACTION: verify property. |
| Privacy-friendly analytics (Plausible or Umami) | Page views, referrers, UTM campaigns, CTA events on public site | **Public portal only (`openschedule.in`).** Disclose in privacy notice. No cross-site tracking, no product telemetry. Self-host Umami or use Plausible per cost/privacy choice. OWNER ACTION: choose & deploy. |
| GitHub Insights / API | Stars, forks, views, clones, referrers | Public repo data. Capture rolling 14-day metrics on schedule. |
| Discord Server Insights | High-level member/activity trends | Community health signal only. |
| Spreadsheet / simple log | Monthly KPI snapshot, baselines, notes | OWNER ACTION: maintain a single source of truth (private). |

**Explicit constraint:** OpenSchedule product has **no outbound telemetry**. Do not add product usage tracking. Analytics must not be bundled into the self-hosted product.

## 5) UTM conventions

Use UTMs on all non-organic campaign links (social posts, community posts, README badges where relevant, newsletters if any).

**Format:**
```text
https://openschedule.in/<path>?utm_source=<source>&utm_medium=<medium>&utm_campaign=<campaign>&utm_content=<content>
```

| Parameter | Rule | Examples |
|---|---|---|
| `utm_source` | Platform/site | `github`, `discord`, `reddit`, `hackernews`, `linkedin`, `devto`, `hashnode`, `x` |
| `utm_medium` | Channel type | `social`, `community`, `referral`, `post`, `readme`, `email` |
| `utm_campaign` | Milestone/initiative (kebab-case) | `prealpha-awareness`, `v0-1-launch`, `v0-3-cp-sat`, `v1-0-launch` |
| `utm_content` | Specific placement/variant | `show-hn-body`, `r-selfhosted-post`, `readme-cta`, `discord-announcement` |

**Rules:**
- Lowercase, hyphenated, no spaces.
- Do not use UTMs on internal links within the same site.
- Keep a short UTM log (link + where posted + date) in the KPI spreadsheet. OWNER ACTION.
- Do not put PII in UTM parameters.

## 6) Reporting cadence

| Report | Frequency | Owner | Contents |
|---|---|---|---|
| Weekly signal check | Weekly (15 min) | OWNER ACTION | GSC clicks/impressions trend, GitHub stars/clones delta, signup requests, notable referrals |
| Monthly KPI snapshot | Monthly | OWNER ACTION | KPI table with deltas, top queries/pages, top referrers, CTA/signups, GitHub/Discord trends, actions next month |
| Release/milestone review | Per release (v0.1–v1.0) | OWNER ACTION | Campaign UTMs performance, announcement reach, docs/install page visits, lessons learned |

## 7) Monthly snapshot template

```md
## KPI Snapshot — YYYY-MM
- Period:
- Stage: pre-alpha / v0.x

### Search (GSC/Bing)
- Impressions: (number or TBD)
- Clicks: (number or TBD)
- CTR:
- Top queries:
- Top pages:

### Portal (public site analytics)
- Visits:
- Top sources/referrers:
- CTA clicks (GitHub/Discord/Signup):
- Signup requests: (submitted / approved)

### GitHub
- Stars (total / +delta):
- Forks (total / +delta):
- Unique cloners (14-day):
- Unique visitors (14-day):

### Community
- Discord members (approx):
- Notable discussions/issues:

### Notes / next actions
- ...
```

## 8) Goals (directional, not promises)

Set numeric targets only after 2–4 weeks of baseline. Until then, use directional goals.

| Stage | Directional goal | Measurement |
|---|---|---|
| Pre-alpha (now) | Establish baseline; confirm indexing; get first qualified signup requests | GSC indexed pages, first non-zero clicks, first signup requests |
| v0.1 | Prove installable artifact attracts operator interest | Install docs visits, GitHub clones, feedback in Discussions/Discord |
| v0.2–v0.3 | Grow problem-solution discovery for forecasting/CP-SAT topics | Non-branded impressions/clicks for cluster A–D queries |
| v0.4–v0.5 | Convert interest into trial intent | Signup requests, docs depth, repeat visitors |
| v1.0 | Credible launch baseline for self-hosted scheduling category | Search visibility, referral traffic, GitHub activity, installs/feedback signals |

**Guardrails:**
- Do not publish target numbers externally as commitments.
- Do not compare to competitors without verifiable data.
- Do not treat stars as product-market fit; pair with installs/feedback when available.
- If a metric cannot be measured reliably, mark `TBD` rather than estimating.

## 9) Optional portal analytics hook (default OFF)

The web build includes an optional, **default-off** analytics hook for the public portal. It is intentionally not part of the self-hosted product and sends no product telemetry.

**Scope guard:** the hook only injects when all of the following are true:
- build flag `VITE_ANALYTICS_PROVIDER` is one of `plausible`, `umami`, or `goatcounter`;
- the page is served on host `openschedule.in`;
- the path is `/` or `/signup` (not `/signin`, signup-received, app routes, API, app host, QA, or localhost).

**Configuration (web image build args / compose env):**

| Variable | Required for | Example |
|---|---|---|
| `VITE_ANALYTICS_PROVIDER` | all providers | `plausible` (or `umami`, `goatcounter`) |
| `VITE_ANALYTICS_SITE_ID` | all providers | `openschedule.in` (Plausible), website ID (Umami), site code or count URL (GoatCounter) |
| `VITE_ANALYTICS_SRC` | Umami; optional override | `https://analytics.example.org/script.js` |

Provider defaults:
- **Plausible:** script `https://plausible.io/js/script.js`, `data-domain` = `VITE_ANALYTICS_SITE_ID` (defaults to `openschedule.in`).
- **Umami:** requires both `VITE_ANALYTICS_SRC` and `VITE_ANALYTICS_SITE_ID` (`data-website-id`).
- **GoatCounter:** `VITE_ANALYTICS_SITE_ID` is a site code (mapped to `https://<code>.goatcounter.com/count`) or a full count URL; default script `https://gc.zgo.at/count.js`.

When all variables are unset (the default), no analytics script is emitted or loaded.

**Disclosure wording to publish when enabled (e.g. privacy notice):**

> OpenSchedule uses privacy-friendly, cookieless analytics on the public portal (`openschedule.in`) to understand aggregate traffic and improve the site. Analytics is not loaded in the self-hosted product or on the application host.

**Implementation:** `frontend/src/seo/analytics.ts` (with tests in `frontend/src/seo/analytics.test.ts`), initialized from `frontend/src/main.tsx`; build args documented in `frontend/Dockerfile`, `deploy/docker-compose.yml`, and `.env.example`.
