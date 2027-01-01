// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it } from "vitest";

import {
  buildAnalyticsScriptSpec,
  initPortalAnalytics,
  isPublicPortalPath,
  isPublicPortalRequest,
  resolvePortalAnalyticsConfig,
} from "./analytics";

describe("portal analytics config (default OFF)", () => {
  it("returns no config when the provider is unset or unknown", () => {
    expect(resolvePortalAnalyticsConfig({})).toBeNull();
    expect(resolvePortalAnalyticsConfig({ VITE_ANALYTICS_PROVIDER: "unknown" })).toBeNull();
  });

  it("resolves Plausible with a default domain and script", () => {
    expect(resolvePortalAnalyticsConfig({ VITE_ANALYTICS_PROVIDER: "plausible" })).toEqual({
      provider: "plausible",
      siteId: "openschedule.in",
      src: "https://plausible.io/js/script.js",
    });
  });

  it("requires a script URL and website ID for Umami", () => {
    expect(resolvePortalAnalyticsConfig({ VITE_ANALYTICS_PROVIDER: "umami" })).toBeNull();
    expect(
      resolvePortalAnalyticsConfig({
        VITE_ANALYTICS_PROVIDER: "umami",
        VITE_ANALYTICS_SITE_ID: "site-1",
      }),
    ).toBeNull();
    expect(
      resolvePortalAnalyticsConfig({
        VITE_ANALYTICS_PROVIDER: "umami",
        VITE_ANALYTICS_SITE_ID: "site-1",
        VITE_ANALYTICS_SRC: "https://analytics.example.com/script.js",
      }),
    ).toEqual({
      provider: "umami",
      siteId: "site-1",
      src: "https://analytics.example.com/script.js",
    });
  });

  it("builds GoatCounter count URL from a site code or full endpoint", () => {
    expect(
      resolvePortalAnalyticsConfig({
        VITE_ANALYTICS_PROVIDER: "goatcounter",
        VITE_ANALYTICS_SITE_ID: "openschedule",
      }),
    ).toEqual({
      provider: "goatcounter",
      siteId: "https://openschedule.goatcounter.com/count",
      src: "https://gc.zgo.at/count.js",
    });
    expect(
      resolvePortalAnalyticsConfig({
        VITE_ANALYTICS_PROVIDER: "goatcounter",
        VITE_ANALYTICS_SITE_ID: "https://stats.example.com/count",
        VITE_ANALYTICS_SRC: "https://stats.example.com/count.js",
      }),
    ).toEqual({
      provider: "goatcounter",
      siteId: "https://stats.example.com/count",
      src: "https://stats.example.com/count.js",
    });
  });

  it("builds provider-specific script attributes", () => {
    expect(
      buildAnalyticsScriptSpec({
        provider: "plausible",
        siteId: "openschedule.in",
        src: "https://plausible.io/js/script.js",
      }),
    ).toEqual({
      src: "https://plausible.io/js/script.js",
      attrs: { "data-domain": "openschedule.in", defer: "true" },
    });
  });
});

describe("portal-only host/path guard", () => {
  it("allows only the canonical portal host and public marketing paths", () => {
    expect(isPublicPortalRequest("openschedule.in", "/")).toBe(true);
    expect(isPublicPortalRequest("openschedule.in", "/signup")).toBe(true);
    expect(isPublicPortalRequest("app.openschedule.in", "/")).toBe(false);
    expect(isPublicPortalRequest("qa.openschedule.in", "/")).toBe(false);
    expect(isPublicPortalRequest("localhost", "/")).toBe(false);
    expect(isPublicPortalPath("/signin")).toBe(false);
    expect(isPublicPortalPath("/signup/received/1")).toBe(false);
  });
});

describe("script injection", () => {
  afterEach(() => {
    document.head
      .querySelectorAll('script[data-openschedule-analytics="true"]')
      .forEach((node) => node.remove());
  });

  it("does not inject anything by default", () => {
    const result = initPortalAnalytics({
      env: {},
      hostname: "openschedule.in",
      pathname: "/",
      doc: document,
    });
    expect(result).toBeNull();
    expect(document.head.querySelector('script[data-openschedule-analytics="true"]')).toBeNull();
  });

  it("does not inject on the app or QA hosts", () => {
    const env = { VITE_ANALYTICS_PROVIDER: "plausible" };
    expect(
      initPortalAnalytics({ env, hostname: "app.openschedule.in", pathname: "/", doc: document }),
    ).toBeNull();
    expect(
      initPortalAnalytics({ env, hostname: "qa.openschedule.in", pathname: "/", doc: document }),
    ).toBeNull();
    expect(document.head.querySelector('script[data-openschedule-analytics="true"]')).toBeNull();
  });

  it("injects the configured script once on the public portal", () => {
    const env = { VITE_ANALYTICS_PROVIDER: "plausible" };
    const first = initPortalAnalytics({
      env,
      hostname: "openschedule.in",
      pathname: "/",
      doc: document,
    });
    expect(first).not.toBeNull();
    expect(first?.src).toBe("https://plausible.io/js/script.js");
    expect(first?.getAttribute("data-domain")).toBe("openschedule.in");
    expect(first?.defer).toBe(true);

    const second = initPortalAnalytics({
      env,
      hostname: "openschedule.in",
      pathname: "/",
      doc: document,
    });
    expect(second).toBeNull();
    expect(document.head.querySelectorAll('script[data-openschedule-analytics="true"]')).toHaveLength(
      1,
    );
  });
});
