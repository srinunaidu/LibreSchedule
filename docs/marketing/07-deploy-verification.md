# 07 — SEO Deploy & Verification Checklist

**Status:** Pre-alpha. Canonical portal host: `https://openschedule.in`. App host: `https://app.openschedule.in`. QA host: `https://qa.openschedule.in`.

Use this checklist after any web image change that touches SEO, prerendering, Caddy, or the public portal.

## 1) DNS and host TLS (owner/ops)

Current production layout on the VPS (`160.187.87.211`):

| Name | Type | Target | TLS / routing |
|---|---|---|---|
| `openschedule.in` | A | VPS IP | Host Caddy → `localhost:8080` (prod web) |
| `www.openschedule.in` | CNAME | `openschedule.in` | Host Caddy 301 → `https://openschedule.in{uri}` |
| `app.openschedule.in` | A | VPS IP | Host Caddy → `localhost:8080` (prod web, `noindex,nofollow`) |
| `qa.openschedule.in` | A | VPS IP | Host Caddy → `localhost:8081` (QA web, `noindex,nofollow`) |

Host Caddy (`/etc/caddy/Caddyfile`) terminates HTTPS with automatic Let's Encrypt certificates and must contain:

```caddyfile
openschedule.in {
    reverse_proxy localhost:8080
}
www.openschedule.in {
    redir https://openschedule.in{uri} permanent
}
app.openschedule.in {
    reverse_proxy localhost:8080
}
qa.openschedule.in {
    reverse_proxy localhost:8081
}
```

Validate and reload after edits:

```bash
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload caddy
systemctl is-active caddy
```

Notes:
- Ports 80/443 must be reachable from the internet for ACME HTTP-01 and HTTPS.
- If DNS is moved behind Cloudflare proxy, set Cloudflare SSL/TLS mode to **Full (strict)** and keep a valid origin certificate on Caddy (or switch Caddy to DNS-01). Do not use Flexible SSL.
- Do not serve the app/QA host as indexable duplicates; container Caddy emits `X-Robots-Tag: noindex, nofollow` for every host except `openschedule.in` and for `/signin`, `/forgot-password`, `/accept-invite`, `/accept-reset`, `/change-password`, and `/api/*`.

## 2) Build and deploy the web image

The web Docker build prerenders `/`, `/signin`, and `/signup` with Playwright Chromium during `npm run build` and bakes `PUBLIC_BASE_URL` into canonical/OG/JSON-LD/robots/sitemap assets.

```bash
# Local proof build
docker build -f frontend/Dockerfile -t openschedule-web:seo \
  --build-arg PUBLIC_BASE_URL=https://openschedule.in .

# VPS deploy (prod + QA use the same repo build)
cd /opt/libreschedule/src
git pull --ff-only
docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env \
  -f deploy/docker-compose.yml up -d --build
docker compose -p libreschedule-qa --env-file /opt/libreschedule/env/qa.env \
  -f deploy/docker-compose.yml up -d --build
```

`SKIP_PRERENDER=1` is available only as an emergency fast-build escape hatch. If used, crawlers receive the SPA shell without prerendered body HTML; do not use it for a public launch build.

Optional portal analytics is **default OFF**. To enable, pass build args `VITE_ANALYTICS_PROVIDER` (`plausible|umami|goatcounter`), `VITE_ANALYTICS_SITE_ID`, and (for Umami/self-hosted) `VITE_ANALYTICS_SRC`. See [06-measurement-and-kpis.md](./06-measurement-and-kpis.md).

## 3) Verify the deployed build

Health:

```bash
curl -sS https://app.openschedule.in/healthz
curl -sS https://app.openschedule.in/readyz
```

Canonical portal (expect HTTP 200 and full prerendered body/head):

```bash
curl -sS -I https://openschedule.in/
curl -sS https://openschedule.in/ | grep -o 'OpenSchedule — Self-hosted workforce scheduling\|Run every shift with confidence\|application/ld+json\|rel="canonical"' | head
curl -sS https://openschedule.in/ | grep -o 'Run every shift with confidence' | head -1
curl -sS -I https://openschedule.in/robots.txt
curl -sS -I https://openschedule.in/sitemap.xml
curl -sS -I https://openschedule.in/og-image.png
curl -sS -I https://openschedule.in/.well-known/security.txt
```

Expected content types: HTML `text/html; charset=utf-8`, robots `text/plain; charset=utf-8`, sitemap `application/xml` or `text/xml`, OG image `image/png`, security.txt `text/plain; charset=utf-8`.

Redirects / noindex:

```bash
# www → apex (301)
curl -sS -I https://www.openschedule.in/

# app host must carry noindex,nofollow
curl -sS -I https://app.openschedule.in/ | grep -i '^x-robots-tag:'

# signin must carry noindex and should not appear in the sitemap
curl -sS -I https://openschedule.in/signin | grep -i '^x-robots-tag:'
curl -sS https://openschedule.in/sitemap.xml
```

## 4) IndexNow ping (Bing/Yandex)

The build serves the IndexNow key file at `https://openschedule.in/openschedule-indexnow-2027.txt`. After a content deploy, notify IndexNow (Bing/Yandex; Google does not use IndexNow):

```bash
curl -sS -X POST https://api.indexnow.org/indexnow \
  -H 'Content-Type: application/json' \
  --data '{
    "host": "openschedule.in",
    "key": "openschedule-indexnow-2027",
    "keyLocation": "https://openschedule.in/openschedule-indexnow-2027.txt",
    "urlList": ["https://openschedule.in/", "https://openschedule.in/signup"]
  }'
```

## 5) Google verification (DNS TXT, HTML file, or meta tag)

Current verification token (account/property-specific; if Search Console shows a different token, use the exact token Search Console shows):

```text
8RIBXhglBWtFfBAMiOqPyMwGpn2xnwcEdqHMTf8B84A
```

**Domain property (DNS):** the token is published as `google-site-verification=8RIBXhglBWtFfBAMiOqPyMwGpn2xnwcEdqHMTf8B84A` at the apex `openschedule.in`. If verification fails, compare that record against the exact token on the Search Console verification screen; replace it in GoDaddy DNS if the token changed, wait for the 1-hour TTL, then reverify.

**URL-prefix property (`https://openschedule.in/`) alternative:** both the HTML file and meta tag are served by the web image:

- `https://openschedule.in/google8RIBXhglBWtFfBAMiOqPyMwGpn2xnwcEdqHMTf8B84A.html`
- `<meta name="google-site-verification" content="8RIBXhglBWtFfBAMiOqPyMwGpn2xnwcEdqHMTf8B84A">` in the page `<head>`

In Search Console: add a URL-prefix property for `https://openschedule.in/`, choose HTML tag (or HTML file) verification, then submit `https://openschedule.in/sitemap.xml`.

## 6) Owner actions that cannot be completed from code

- GitHub repo Settings → About: set Description, Website `https://openschedule.in`, topics from [05-launch-and-distribution-plan.md](./05-launch-and-distribution-plan.md), and upload `frontend/public/og-image.png` as Social preview.
- Google Search Console: verify `openschedule.in` (DNS TXT, HTML tag, or HTML file) and submit `https://openschedule.in/sitemap.xml`. Without Search Console verification Google indexing is not guaranteed to be fast; a one-word competitive query like `schedule` is not a realistic ranking target for a new pre-alpha domain.
- Bing Webmaster Tools: verify `openschedule.in` (import from GSC or DNS), submit `https://openschedule.in/sitemap.xml`; IndexNow ping above accelerates discovery.
- If portal analytics is enabled, deploy the chosen provider and publish the disclosure text from [06-measurement-and-kpis.md](./06-measurement-and-kpis.md).
- Check external links and social previews after the first deploy; replace demo screenshots only when they show real shipped UI.
