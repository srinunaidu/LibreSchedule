// SPDX-License-Identifier: Apache-2.0
/**
 * Optional privacy-friendly analytics hook for the public portal only.
 *
 * Default OFF. Configured at web image build time with:
 *   VITE_ANALYTICS_PROVIDER=plausible|umami|goatcounter
 *   VITE_ANALYTICS_SITE_ID=<domain, website id, or GoatCounter site code>
 *   VITE_ANALYTICS_SRC=<optional script URL override>
 *
 * The script is only injected on the canonical public portal host
 * (openschedule.in) and only on public marketing pages (/ and /signup).
 * The self-hosted product has no telemetry and never loads analytics.
 */

export type PortalAnalyticsProvider = "plausible" | "umami" | "goatcounter";

export const PORTAL_HOST = "openschedule.in";

const PUBLIC_PORTAL_PATHS = new Set(["/", "/signup"]);

export interface PortalAnalyticsConfig {
  provider: PortalAnalyticsProvider;
  siteId: string;
  src: string;
}

export interface AnalyticsScriptSpec {
  src: string;
  attrs: Record<string, string>;
}

type AnalyticsEnv = {
  VITE_ANALYTICS_PROVIDER?: string;
  VITE_ANALYTICS_SITE_ID?: string;
  VITE_ANALYTICS_SRC?: string;
};

function normalizeProvider(value: string | undefined): PortalAnalyticsProvider | null {
  const provider = (value ?? "").trim().toLowerCase();
  if (provider === "plausible" || provider === "umami" || provider === "goatcounter") {
    return provider;
  }
  return null;
}

export function isPublicPortalPath(pathname: string): boolean {
  return PUBLIC_PORTAL_PATHS.has(pathname);
}

export function isPublicPortalRequest(hostname: string, pathname: string): boolean {
  return hostname.toLowerCase() === PORTAL_HOST && isPublicPortalPath(pathname);
}

export function resolvePortalAnalyticsConfig(
  input: AnalyticsEnv,
): PortalAnalyticsConfig | null {
  const provider = normalizeProvider(input.VITE_ANALYTICS_PROVIDER);
  if (!provider) return null;

  const siteId = (input.VITE_ANALYTICS_SITE_ID ?? "").trim();
  const src = (input.VITE_ANALYTICS_SRC ?? "").trim();

  if (provider === "plausible") {
    return {
      provider,
      siteId: siteId || PORTAL_HOST,
      src: src || "https://plausible.io/js/script.js",
    };
  }
  if (provider === "umami") {
    if (!siteId || !src) return null;
    return { provider, siteId, src };
  }
  // GoatCounter: siteId may be a site code or a full count endpoint URL.
  if (!siteId) return null;
  const countUrl = /^https?:\/\//i.test(siteId)
    ? siteId
    : `https://${siteId}.goatcounter.com/count`;
  return {
    provider,
    siteId: countUrl,
    src: src || "https://gc.zgo.at/count.js",
  };
}

export function buildAnalyticsScriptSpec(config: PortalAnalyticsConfig): AnalyticsScriptSpec {
  if (config.provider === "plausible") {
    return { src: config.src, attrs: { "data-domain": config.siteId, defer: "true" } };
  }
  if (config.provider === "umami") {
    return { src: config.src, attrs: { "data-website-id": config.siteId, defer: "true" } };
  }
  return { src: config.src, attrs: { "data-goatcounter": config.siteId, defer: "true" } };
}

export function initPortalAnalytics(options?: {
  env?: AnalyticsEnv;
  hostname?: string;
  pathname?: string;
  doc?: Document;
}): HTMLScriptElement | null {
  const env: AnalyticsEnv = options?.env ?? {
    VITE_ANALYTICS_PROVIDER: import.meta.env.VITE_ANALYTICS_PROVIDER,
    VITE_ANALYTICS_SITE_ID: import.meta.env.VITE_ANALYTICS_SITE_ID,
    VITE_ANALYTICS_SRC: import.meta.env.VITE_ANALYTICS_SRC,
  };
  const hostname =
    options?.hostname ?? (typeof window !== "undefined" ? window.location.hostname : "");
  const pathname =
    options?.pathname ?? (typeof window !== "undefined" ? window.location.pathname : "");

  if (!isPublicPortalRequest(hostname, pathname)) return null;
  const config = resolvePortalAnalyticsConfig(env);
  if (!config) return null;

  const doc = options?.doc ?? document;
  if (doc.querySelector('script[data-openschedule-analytics="true"]')) return null;

  const spec = buildAnalyticsScriptSpec(config);
  const script = doc.createElement("script");
  script.src = spec.src;
  script.setAttribute("data-openschedule-analytics", "true");
  for (const [name, value] of Object.entries(spec.attrs)) {
    if (name === "defer") {
      script.defer = true;
    } else {
      script.setAttribute(name, value);
    }
  }
  doc.head.appendChild(script);
  return script;
}
