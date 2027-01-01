# 04 — Technical SEO Checklist

**Status:** Pre-alpha. Public portal is a React + TypeScript + Vite SPA. Canonical brand: OpenSchedule. `PUBLIC_BASE_URL` default `https://openschedule.in`.

**Legend:** DONE = implemented (reference noted). TODO = not done. VERIFY = implemented but needs confirmation in current deploy. OWNER ACTION = needs a human/owner decision.

## Checklist

| Item | Current | Required action | Owner | Status |
|---|---|---|---|---|
| Title tags | Per-page title/meta foundation implemented in SEO technical foundation. | Ensure every indexable public page has a unique title ≤ 60 chars; format `Primary keyword \| OpenSchedule`. Verify `/`, `/signup`, `/signin` in deployed build. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY titles per page |
| Meta descriptions | Meta description foundation implemented. | Unique meta description per indexable page, 150–160 chars, factual, no hype. Verify deployed values. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY copy |
| Canonical tags | Canonical tags implemented; `PUBLIC_BASE_URL` configurable, default `https://openschedule.in`. | Ensure absolute canonical on every indexable public page; confirm `PUBLIC_BASE_URL` set correctly in prod; one canonical host/protocol enforced (HTTPS). | Dev/SEO | DONE (seo-technical-foundation) — VERIFY prod config |
| Open Graph (OG) tags | OG meta foundation implemented. | Verify `og:title`, `og:description`, `og:url`, `og:type`, `og:image` on indexable pages. Values must match canonical brand (OpenSchedule) and real page content. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY |
| Twitter cards | Twitter card meta implemented. | Verify `twitter:card` (summary_large_image when OG image ready), `twitter:title`, `twitter:description`, `twitter:image`. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY |
| JSON-LD structured data | JSON-LD foundation implemented (Organization/WebSite/SoftwareApplication as applicable). | Verify fields are truthful (no fake ratings, no unavailable features). Add `FAQPage` only when real FAQ content is visible on page. Keep license/URLs accurate. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY accuracy |
| robots.txt | robots.txt implemented. | Verify deployed at `https://openschedule.in/robots.txt`; allows public portal pages; references sitemap URL; does not block required assets. Keep app/QA hosts separately controlled. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY deployed |
| XML sitemap | Sitemap implemented. | Verify deployed at canonical sitemap URL; contains only canonical, indexable, 200 URLs (`/`, `/signup` if indexable). Exclude `/signin`, app host, QA, redirects, params. Auto-update on page changes. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY contents |
| Private route noindex (portal) | Noindex foundation implemented for non-public routes. | Ensure `/signin` and any authenticated/private portal routes emit `noindex` (meta robots and/or X-Robots-Tag). Exclude from sitemap. | Dev/SEO | DONE (seo-technical-foundation) — VERIFY `/signin` |
| QA + app-host noindex | Noindex rules implemented/planned per foundation. | Ensure `https://app.openschedule.in` serves `noindex,nofollow` on all routes (X-Robots-Tag + meta). Ensure QA/staging hosts are `noindex,nofollow` and ideally behind auth. Confirm no QA/app host appears in public sitemap. | Dev/Ops | DONE (seo-technical-foundation) — VERIFY deployed headers |
| Prerender / SSR for public pages | SPA only (React+TS+Vite). No prerender/SSR confirmed. | Add prerender (e.g., vite prerender plugin) or SSR/SSG for indexable public pages (`/`, `/signup`, `/signin` meta) so crawlers see full HTML. Evaluate effort vs. pre-alpha priority. | Dev | TODO |
| Final OG image | No final OG image confirmed. | Create branded 1200×630 OG image (OpenSchedule name, clear value prop, no fake UI claims). Add to repo/static assets; reference in OG/Twitter meta; verify social previews. | Design/Dev | TODO |
| Favicon / app icons | Not confirmed in this plan. | Provide favicon.ico, SVG icon, apple-touch-icon, web manifest icons. Ensure consistent OpenSchedule branding. | Design/Dev | TODO — VERIFY current state |
| 404 page | Not confirmed. | Serve a branded 404 for unknown public routes with nav back to `/` and noindex. SPA fallback must not return 200 for missing routes (soft-404 risk). | Dev | TODO — VERIFY |
| Performance (Core Web Vitals) | Not measured here. | Measure LCP/INP/CLS on public pages (PageSpeed Insights/CrUX when available). Optimize images/fonts/JS bundle; keep SPA payload light. Set baseline before launch. | Dev | TODO |
| HTTPS | Assumed for `openschedule.in` / `app.openschedule.in`. | Enforce HTTPS everywhere; HSTS (when safe); redirect HTTP→HTTPS. Verify cert renewal. | Ops | VERIFY |
| URL hygiene / redirects | Not confirmed. | Enforce single canonical host; 301 non-canonical host/protocol/trailing-slash variants. No broken internal links. Clean 404s. | Dev/Ops | TODO — VERIFY |
| Brand consistency (OpenSchedule vs LibreSchedule) | Canonical brand is OpenSchedule; repo name is LibreSchedule. | Use "OpenSchedule" on all public pages, meta, schema, OG, docs. Add footer/about note only where needed; reconcile repo name. | Owner/Dev | OPEN ITEM (repo/product naming reconciliation) |
| PUBLIC_BASE_URL config | Default `https://openschedule.in` (configurable). | Confirm prod/staging envs set correct `PUBLIC_BASE_URL`; ensure canonicals/sitemap/robots/OG URLs resolve from it. QA must not use production canonical. | Dev/Ops | VERIFY |
| Analytics (public site only) | No analytics confirmed; product has no outbound telemetry. | If added, use privacy-friendly analytics (Plausible/Umami) on public portal only, disclosed; never on product telemetry. See measurement doc. | OWNER ACTION | TODO |
| Search Console / Bing Webmaster | Not confirmed. | Verify domain/property in GSC and Bing Webmaster after deploy; submit sitemap; monitor index coverage. | OWNER ACTION | TODO |

## Priority order (small team)

1. **VERIFY deployed foundation** — title/meta/canonical/OG/Twitter/JSON-LD/robots/sitemap/noindex on `openschedule.in` and noindex on `app.openschedule.in`/QA.
2. **Fix brand consistency** — OpenSchedule everywhere public-facing (OPEN ITEM: repo naming).
3. **Prerender public pages** — biggest SPA SEO gap.
4. **Final OG image + favicon/icons** — needed before social launch.
5. **404 + URL hygiene** — avoid soft-404s and duplicate signals.
6. **Performance baseline** — before launch push.
7. **GSC/Bing + analytics** — when public launch begins.

## Evidence/reference

- Implemented items marked DONE reference: **`seo-technical-foundation`** (internal implementation milestone). Verify against deployed production/QA behavior before claiming externally.
