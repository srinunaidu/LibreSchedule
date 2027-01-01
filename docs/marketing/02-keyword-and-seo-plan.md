# 02 — Keyword & SEO Plan

**Status:** Pre-alpha. Targets informational/problem-aware intent until software is released. No local SEO/GBP.

## 1) SEO goals (realistic, pre-alpha)

- Make `openschedule.in` indexable for the right problem/solution queries.
- Capture early intent around self-hosted/open-source workforce scheduling for fixed shifts.
- Build topical authority with docs/content that match the actual product scope.
- Convert qualified visitors to: GitHub repo visits, Discord joins, GitHub Discussions participation, and signup requests.

## 2) Keyword clusters & intent

| Cluster | Intent | Primary keyword (example) | Secondary keywords (examples) |
|---|---|---|---|
| A. Category (self-hosted) | Commercial/informational | self-hosted employee scheduling software | self hosted workforce scheduling, open source scheduling software self hosted, on-premise staff scheduling software |
| B. Open-source scheduling | Commercial/informational | open source employee scheduling software | open source workforce scheduler, apache 2.0 scheduling software, open source staff scheduling tool |
| C. Fixed-shift salaried | Problem/solution | fixed shift scheduling software | salaried employee shift scheduling, fixed shift roster software, staff scheduling fixed shifts |
| D. Constraint-based / OR-Tools | Technical/informational | constraint based employee scheduling | OR-Tools scheduling, CP-SAT shift scheduling, constraint programming staff roster |
| E. Demand forecasting to schedule | Problem/solution | workforce demand forecasting and scheduling | demand forecasting for staffing, schedule generation from demand forecast, workforce planning forecast to roster |
| F. Privacy/offline/no-telemetry | Trust/informational | employee scheduling software no telemetry | offline staff scheduling software, scheduling software without external dependencies, LAN employee scheduling |
| G. Spreadsheet alternative | Problem-aware | spreadsheet alternative for employee scheduling | replace excel shift schedule, staff roster spreadsheet problems, automated roster from spreadsheet |
| H. Docker/self-host deploy | Technical/how-to | deploy employee scheduling with docker compose | self host scheduling app docker, single vm scheduling software, docker compose workforce scheduler |

**Notes:**
- Prioritize clusters A–D and G for early discovery; E/F/H support authority and conversion.
- Avoid high-volume generic "employee scheduling" head terms dominated by SaaS unless paired with modifiers (open source, self-hosted, fixed shift, Docker).

## 3) Page → keyword map

| Page (URL) | Primary target | Secondary targets | Intent | Notes |
|---|---|---|---|---|
| `/` (portal landing) | self-hosted open source employee scheduling software | fixed shift scheduling, workforce schedule generation, docker compose self hosted scheduler | Commercial/informational | Core value prop + pillars + CTA (GitHub/Discord/signup). One H1. |
| `/signup` | openschedule signup / request access | join openschedule, openschedule early access | Navigational/transactional | **Noindex recommended if it's a gated/app-flow page with thin content;** otherwise index only if it has unique value. Default: keep indexable only if it serves as a real "request access" landing with copy; see indexability rules. |
| `/signin` | openschedule sign in | — | Navigational | **Noindex** (utility page). |
| `docs/` or docs site home (future, `openschedule.in/docs` or docs host) | openschedule documentation | self hosted scheduling docs, install openschedule | Informational | Plan when docs site exists. |
| `/install` or `/docs/install` (future) | deploy employee scheduling with docker compose | self host scheduling single vm, linux docker scheduling install | How-to | Publish when install is real (v0.1+). |
| `/features/demand-forecasting` (future) | workforce demand forecasting for scheduling | demand forecasting staffing fixed shifts | Informational | Publish when v0.2 ships. |
| `/features/schedule-generation` (future) | constraint based employee scheduling | OR-Tools CP-SAT scheduling, fixed shift roster generator | Informational/technical | Publish when v0.3 ships. |
| `/features/employee-self-service` (future) | employee self service schedule | ESS schedule access web | Informational | Publish when v0.4 ships. |
| `/compare/spreadsheets` (future) | spreadsheet alternative for employee scheduling | replace excel shift schedule | Problem-aware | Can publish pre-release as problem content if clearly labeled. |
| `/compare/self-hosted-vs-saas-scheduling` (future) | self hosted vs saas employee scheduling | on premise scheduling vs cloud | Commercial investigation | Generic comparison; no fabricated competitor pricing. |
| GitHub repo README | open source workforce scheduling suite | openschedule github, libreschedule | Navigational | Treat as secondary landing; keep consistent with portal. |

**Rule:** do not create pages for out-of-MVP features presented as available (payroll, mobile app, HRIS connectors, etc.).

## 4) On-page rules

| Element | Rule |
|---|---|
| Title tag | ≤ 60 characters (aim 50–58). Format: `Primary keyword | OpenSchedule` or `OpenSchedule — Value prop`. Unique per page. |
| Meta description | 150–160 characters. State what it is, who for, key differentiator (self-hosted/open source/fixed shifts). No hype. |
| H1 | Exactly one per page. Matches page intent; not identical to title but aligned. |
| Headings | Logical H2/H3 hierarchy. Use descriptive headings (not "Features" alone). Include secondary terms naturally. |
| Internal links | Each page links to ≥ 2 relevant pages (home ↔ features/docs/signup/community). Use descriptive anchors. |
| Copy | Lead with what/for whom/deployment model. Include pre-alpha status where relevant. Facts over adjectives. |
| Images | Descriptive file names, alt text, compressed. OG image 1200×630 when final asset exists (TODO). |
| URL slugs | Lowercase, hyphenated, short, stable. No dates/IDs for evergreen pages. |
| Canonical | Absolute canonical on every indexable public page pointing to `PUBLIC_BASE_URL` + path. |
| Indexability | Only intended public pages indexable; utility/private/app/qa hosts noindex. |

## 5) Structured data plan

Use JSON-LD. Only emit types/fields that are true and visible on the page.

| Schema | Where | Required fields (truthful only) | Status |
|---|---|---|---|
| `Organization` | `/` (site-wide entity) | name "OpenSchedule", url (PUBLIC_BASE_URL), logo (when final), sameAs (GitHub repo, Discord) | DONE in SEO technical foundation (verify fields match final assets) |
| `WebSite` | `/` | name, url, potentialAction only if site search exists (likely not now) | DONE / verify |
| `SoftwareApplication` | `/` (or dedicated product page) | name, applicationCategory (BusinessApplication), operatingSystem ("Linux (Docker)"), offers (price 0, priceCurrency INR or USD — only if accurately representing free/Apache-2.0; avoid misleading), description, url, license (Apache-2.0 URL). **Do not add aggregateRating/review if none.** | DONE in SEO technical foundation (review for accuracy) |
| `FAQPage` | `/` or FAQ section/page | Only real questions/answers shown on page. Good candidates: "Is OpenSchedule released?", "Is it self-hosted?", "Does it send telemetry?", "What shifts does it support?" | Planned when FAQ block is added; mark TODO |
| `BreadcrumbList` | Future docs/feature pages | name + item URL per level | Planned with docs site |
| `Article`/`TechArticle` | Future blog/docs articles | headline, datePublished, dateModified, author, publisher | Planned with content publishing |

**Guardrail:** never add structured data for features not in product (e.g., mobile app) or fake ratings.

## 6) Canonical & URL rules

- Canonical base: `PUBLIC_BASE_URL` (configurable), default `https://openschedule.in`.
- Every indexable public page: `<link rel="canonical" href="{PUBLIC_BASE_URL}{path}">` (absolute).
- Enforce one preferred host/protocol (HTTPS, non-www or www — pick one; default assumption: `https://openschedule.in`). Redirect others to canonical.
- Trailing slash policy: pick one and enforce consistently (recommend: no trailing slash except root).
- Noindex pages should still have a canonical where sensible, but indexability signal is the robots directive.

## 7) Indexability rules

| Surface | Index? | Directive / mechanism |
|---|---|---|
| Portal public pages: `/`, `/signup` (only if real landing copy) | Indexable | `index,follow` (or default indexable) + in sitemap |
| `/signin` | Noindex | `noindex,follow` (or `noindex,nofollow`) + exclude from sitemap |
| App host `https://app.openschedule.in` (all routes) | Noindex | `X-Robots-Tag: noindex, nofollow` and/or meta robots; disallow in robots as appropriate; block from search |
| Private/authenticated app routes (any) | Noindex | Noindex + require auth; never in sitemap |
| QA/staging hosts | Noindex | `noindex,nofollow` + HTTP auth/basic auth where possible; never in sitemap |
| Non-canonical hosts/protocols | N/A | 301 to canonical PUBLIC_BASE_URL |

**Sitemap:** include only canonical, indexable, 200 public URLs. Exclude `/signin`, app host, QA, redirects, errors.

## 8) Local SEO / GBP

**N/A.** OpenSchedule is a self-hosted software project, not a local business. No Google Business Profile, no local citations, no location pages. If a company entity is formed later, revisit as a separate decision (OWNER ACTION / OPEN ITEM).
