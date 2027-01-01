# 04 — Technical SEO Checklist

**Status:** Pre-alpha. Public portal is a React + TypeScript + Vite SPA. Canonical brand: OpenSchedule. `PUBLIC_BASE_URL` default `https://openschedule.in`.

**Legend:** DONE = implemented (reference noted). TODO = not done. VERIFY = implemented but needs confirmation in current deploy. OWNER ACTION = needs a human/owner decision.

## Checklist

| Item | Current | Required action | Owner | Status |
|---|---|---|---|---|
| Title tags | Per-page title/meta foundation implemented in SEO technical foundation. | Ensure every indexable public page has a unique title ≤ 60 chars; format `Primary keyword \| OpenSchedule`. Verify `/`, `/signup`, `/signin` in deployed build. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY titles per page |
| Meta descriptions | Keyword-aligned meta description implemented (open-source, self-hosted shift scheduling). | Verify deployed value; keep 150–160 chars, factual, no hype. | Dev/SEO | DONE (keyword-aligned) — VERIFY copy |
| Canonical tags | Canonical tags implemented; `PUBLIC_BASE_URL` configurable, default `https://openschedule.in`. | Ensure absolute canonical on every indexable public page; confirm `PUBLIC_BASE_URL` set correctly in prod; one canonical host/protocol enforced (HTTPS). | Dev/SEO | DONE (code) — VERIFY prod config |
| Open Graph (OG) tags | OG meta foundation implemented. | Verify `og:title`, `og:description`, `og:url`, `og:type`, `og:image` on indexable pages. Values must match canonical brand (OpenSchedule) and real page content. | Dev/SEO | DONE (code) — VERIFY |
| Twitter cards | Twitter card meta implemented. | Verify `twitter:card` (summary_large_image when OG image ready), `twitter:title`, `twitter:description`, `twitter:image`. | Dev/SEO | DONE (code) — VERIFY |
| JSON-LD structured data | JSON-LD foundation implemented (Organization/WebSite/SoftwareApplication as applicable). | Verify fields are truthful (no fake ratings, no unavailable features). Add `FAQPage` only when real FAQ content is visible on page. Keep license/URLs accurate. | Dev/SEO | DONE (synced to landing FAQ) — VERIFY accuracy |
| robots.txt | robots.txt generated at build time from `PUBLIC_BASE_URL`. | Verify deployed at `https://openschedule.in/robots.txt`; allows public portal pages; references sitemap URL; does not block required assets. Keep app/QA hosts separately controlled. | Dev/SEO | DONE (code) — VERIFY deployed |
| XML sitemap | Sitemap generated at build time; contains only `/` and `/signup` (utility `/signin` excluded). | Verify deployed at canonical sitemap URL; contains only canonical, indexable, 200 URLs. Exclude `/signin`, app host, QA, redirects, params. Auto-update on page changes. | Dev/SEO | DONE (code) — VERIFY contents |
| Private route noindex (portal) | `useRobotsMeta("noindex,nofollow")` on AppShell, ChangePassword, SignIn, ForgotPassword, AcceptToken, SignupReceived, error pages; Caddy header for UI paths. | Verify `/signin` and private routes emit `noindex` (meta robots and/or X-Robots-Tag) and are excluded from sitemap. | Dev/SEO | DONE (code) — VERIFY deployed |
| QA + app-host noindex | Container Caddy emits `X-Robots-Tag: noindex, nofollow` for every host except `openschedule.in` and for `/api/*` + utility paths. | Verify `https://app.openschedule.in` and `https://qa.openschedule.in` return `noindex,nofollow` and never appear in the public sitemap. | Dev/Ops | DONE (code) — VERIFY deployed headers |
| Prerender / SSR for public pages | Build-time Playwright prerender of `/`, `/signin`, `/signup` baked into the Docker web image (`frontend/Dockerfile`). | Verify deployed HTML contains body text ("Run every shift with confidence"), head tags, and JSON-LD. Keep `SKIP_PRERENDER=1` as emergency escape hatch only. | Dev | DONE — VERIFY deployed |
| Final OG image | Branded 1200×630 open-graph image created at `frontend/public/og-image.png`. | Replace only if brand art changes; verify served and upload as GitHub social preview (owner action). | Design/Dev | DONE (asset) — VERIFY served/social preview |
| Favicon / app icons | `favicon.png` (64×64) and `apple-touch-icon.png` (180×180) exist in `frontend/public/`. | Verify served with correct content types; add SVG/manifest icons only if needed later. | Dev | DONE (existing assets) — VERIFY served |
| 404 page | Branded error pages exist for `/403`, `/404`, `/500` with noindex meta. | Confirm unknown paths do not return soft-404 indexable SPA fallback; keep documented. Caddy fallback currently returns 200 for unknown routes. | Dev | TODO — soft-404 policy pending |
| Performance (Core Web Vitals) | Not measured here. | Measure LCP/INP/CLS on public pages (PageSpeed Insights/CrUX when available). Optimize images/fonts/JS bundle; keep SPA payload light. Set baseline before launch. | Dev | TODO |
| HTTPS | Host Caddy terminates HTTPS with automatic Let's Encrypt certs for `openschedule.in`, `www.openschedule.in`, `app.openschedule.in`, `qa.openschedule.in`; `www` 301 redirects to apex. | Verify cert renewal and HTTP→HTTPS redirects; update host Caddy per [07-deploy-verification.md](./07-deploy-verification.md) if migrating hosts/Cloudflare. | Ops | DONE (host config) — VERIFY cert/renewal |
| URL hygiene / redirects | `www.openschedule.in` 301 → `https://openschedule.in{uri}`; app/QA hosts noindex. | Verify canonical host, trailing-slash variants, unknown-route policy, no broken internal links. | Dev/Ops | PARTIAL — trailing slash/404 policy still TODO |
| Brand consistency (OpenSchedule vs LibreSchedule) | Canonical brand is OpenSchedule; repo name is LibreSchedule; README top and public metadata use OpenSchedule. | Use "OpenSchedule" on all public pages, meta, schema, OG, docs. Add footer/about note only where needed; reconcile repo name (owner decision). | Owner/Dev | OPEN ITEM (repo/product naming reconciliation) |
| PUBLIC_BASE_URL config | Build arg in `frontend/Dockerfile` and `deploy/docker-compose.yml`, default `https://openschedule.in`; documented in `.env.example`. | Confirm prod/staging builds set correct `PUBLIC_BASE_URL`; verify canonicals/sitemap/robots/OG URLs; QA must not use production canonical in sitemap/public indexing. | Dev/Ops | DONE (code) — VERIFY prod build |
| Analytics (public site only) | Optional privacy-friendly hook implemented (`frontend/src/seo/analytics.ts`), default OFF, only loads on `openschedule.in` for `/` and `/signup`; product has no telemetry. | If enabling, choose provider, rebuild with `VITE_ANALYTICS_*` args, publish disclosure wording from [06-measurement-and-kpis.md](./06-measurement-and-kpis.md). | OWNER ACTION | DONE (hook, default OFF) — enable decision pending |
| Search Console / Bing Webmaster | GSC Domain property verified via DNS TXT (2027-01-01). IndexNow ping accepted (HTTP 200/202). Bing Webmaster verification pending. | Submit sitemap in GSC/Bing and request indexing for `/` and `/signup`; monitor index coverage. | OWNER ACTION | PARTIAL — GSC verified; sitemap/indexing + Bing pending |

## Priority order (small team)

1. **VERIFY deployed foundation** — title/meta/canonical/OG/Twitter/JSON-LD/robots/sitemap/noindex on `openschedule.in` and noindex on `app.openschedule.in`/QA using [07-deploy-verification.md](./07-deploy-verification.md).
2. **Fix brand consistency** — OpenSchedule everywhere public-facing (OPEN ITEM: repo naming).
3. **Finish launch hygiene** — soft-404/unknown-route policy, trailing-slash and 404 checks.
4. **Performance baseline** — before launch push.
5. **GSC/Bing + analytics decision** — when public launch begins.

## Evidence/reference

- Implemented items marked DONE reference code in `frontend/`, `frontend/Dockerfile`, `deploy/Caddyfile`, and the deploy/verify steps in [07-deploy-verification.md](./07-deploy-verification.md).
- Production curl evidence should be recorded in the release/launch notes after each deploy; do not mark external owner actions complete until they are actually performed.
