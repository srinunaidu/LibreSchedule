// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import indexHtml from "../../index.html?raw";
import { strings } from "../i18n/strings";
import {
  DEFAULT_PUBLIC_BASE_URL,
  SEO_DESCRIPTION,
  SEO_TITLE,
  buildFaqJsonLd,
  buildJsonLdGraph,
  buildOrganizationJsonLd,
  buildSoftwareApplicationJsonLd,
  buildWebSiteJsonLd,
  faqItems,
  isNoindexPath,
  isPrivatePath,
} from "./seo";

describe("SEO constants", () => {
  it("exposes required public SEO constants", () => {
    expect(DEFAULT_PUBLIC_BASE_URL).toBe("https://openschedule.in");
    expect(SEO_TITLE).toBe("OpenSchedule — Self-hosted workforce scheduling");
    expect(SEO_TITLE.length).toBeLessThanOrEqual(60);
    expect(SEO_DESCRIPTION.length).toBeGreaterThanOrEqual(120);
    expect(SEO_DESCRIPTION.length).toBeLessThanOrEqual(160);
    expect(SEO_DESCRIPTION).toMatch(/self-hosted/i);
    expect(SEO_DESCRIPTION).toMatch(/open-source/i);
    expect(SEO_DESCRIPTION).toMatch(/forecast demand/i);
    expect(SEO_DESCRIPTION).toMatch(/fair schedules/i);
    expect(SEO_DESCRIPTION).toMatch(/self-service/i);
    expect(SEO_DESCRIPTION).toMatch(/reporting/i);
  });
});

describe("FAQ JSON-LD builder", () => {
  it("matches the landing FAQ strings exactly", () => {
    const items = faqItems();
    expect(items).toEqual([
      { question: strings.landing.faq1Q, answer: strings.landing.faq1A },
      { question: strings.landing.faq2Q, answer: strings.landing.faq2A },
      { question: strings.landing.faq3Q, answer: strings.landing.faq3A },
      { question: strings.landing.faq4Q, answer: strings.landing.faq4A },
      { question: strings.landing.faq5Q, answer: strings.landing.faq5A },
    ]);
  });

  it("builds a valid FAQPage schema", () => {
    const faq = buildFaqJsonLd();
    expect(faq["@context"]).toBe("https://schema.org");
    expect(faq["@type"]).toBe("FAQPage");
    expect(faq.mainEntity).toHaveLength(5);
    expect(faq.mainEntity[0]).toEqual({
      "@type": "Question",
      name: strings.landing.faq1Q,
      acceptedAnswer: { "@type": "Answer", text: strings.landing.faq1A },
    });
    expect(faq.mainEntity[4]).toEqual({
      "@type": "Question",
      name: strings.landing.faq5Q,
      acceptedAnswer: { "@type": "Answer", text: strings.landing.faq5A },
    });
  });
});

describe("JSON-LD graph builder", () => {
  it("includes SoftwareApplication, Organization, WebSite, and FAQPage", () => {
    const graph = buildJsonLdGraph(DEFAULT_PUBLIC_BASE_URL);
    expect(graph.map((node) => node["@type"])).toEqual([
      "SoftwareApplication",
      "Organization",
      "WebSite",
      "FAQPage",
    ]);
  });

  it("builds SoftwareApplication with required fields", () => {
    const node = buildSoftwareApplicationJsonLd(DEFAULT_PUBLIC_BASE_URL);
    expect(node.name).toBe("OpenSchedule");
    expect(node.applicationCategory).toBe("BusinessApplication");
    expect(node.operatingSystem).toBe("Linux (Docker)");
    expect(node.isAccessibleForFree).toBe(true);
    expect(node.offers).toEqual({
      "@type": "Offer",
      price: 0,
      priceCurrency: "USD",
    });
    expect(node.url).toBe("https://openschedule.in");
    expect(node.featureList.length).toBeGreaterThan(0);
  });

  it("builds Organization with required links", () => {
    const node = buildOrganizationJsonLd(DEFAULT_PUBLIC_BASE_URL);
    expect(node.name).toBe("OpenSchedule");
    expect(node.url).toBe("https://openschedule.in");
    expect(node.logo).toBe("https://openschedule.in/favicon.png");
    expect(node.sameAs).toContain("https://github.com/srinunaidu/LibreSchedule");
    expect(node.sameAs).toContain("https://discord.gg/mjJUwZjWEw");
  });

  it("builds WebSite with required fields", () => {
    const node = buildWebSiteJsonLd(DEFAULT_PUBLIC_BASE_URL);
    expect(node.name).toBe("OpenSchedule");
    expect(node.url).toBe("https://openschedule.in");
  });
});

describe("index.html SEO markup", () => {
  it("contains the required SEO tags and canonical/OG/Twitter metadata", () => {
    expect(indexHtml).toContain("<title>OpenSchedule — Self-hosted workforce scheduling</title>");
    expect(indexHtml).toContain('name="description"');
    expect(indexHtml).toContain(SEO_DESCRIPTION);
    expect(indexHtml).toContain('rel="canonical" href="%PUBLIC_BASE_URL%/"');
    expect(indexHtml).toContain('name="robots" content="index,follow"');
    expect(indexHtml).toContain('property="og:type" content="website"');
    expect(indexHtml).toContain('property="og:site_name" content="OpenSchedule"');
    expect(indexHtml).toContain('property="og:title" content="OpenSchedule — Self-hosted workforce scheduling"');
    expect(indexHtml).toContain('property="og:url" content="%PUBLIC_BASE_URL%/"');
    expect(indexHtml).toContain('property="og:image" content="%PUBLIC_BASE_URL%/og-image.png"');
    expect(indexHtml).toContain('property="og:image:width" content="1200"');
    expect(indexHtml).toContain('property="og:image:height" content="630"');
    expect(indexHtml).toContain('name="twitter:card" content="summary_large_image"');
    expect(indexHtml).toContain('name="twitter:title" content="OpenSchedule — Self-hosted workforce scheduling"');
    expect(indexHtml).toContain('name="twitter:image" content="%PUBLIC_BASE_URL%/og-image.png"');
  });

  it("contains FAQ JSON-LD that matches the landing FAQ strings exactly", () => {
    for (const item of faqItems()) {
      expect(indexHtml).toContain(item.question);
      expect(indexHtml).toContain(item.answer);
    }
    expect(indexHtml).toContain('"@type": "FAQPage"');
    expect(indexHtml).toContain('"@type": "SoftwareApplication"');
    expect(indexHtml).toContain('"@type": "Organization"');
    expect(indexHtml).toContain('"@type": "WebSite"');
  });
});

describe("private route noindex classification", () => {
  it("treats app routes as private and public routes as public", () => {
    expect(isPrivatePath("/dashboard")).toBe(true);
    expect(isPrivatePath("/schedules/123")).toBe(true);
    expect(isPrivatePath("/me/time-off")).toBe(true);
    expect(isPrivatePath("/admin/signup-requests")).toBe(true);
    expect(isPrivatePath("/")).toBe(false);
    expect(isPrivatePath("/signin")).toBe(false);
    expect(isPrivatePath("/signup")).toBe(false);
    expect(isPrivatePath("/forgot-password")).toBe(false);
  });

  it("classifies utility/auth pages as noindex while keeping the landing and signup indexable", () => {
    expect(isNoindexPath("/")).toBe(false);
    expect(isNoindexPath("/signup")).toBe(false);
    expect(isNoindexPath("/signin")).toBe(true);
    expect(isNoindexPath("/forgot-password")).toBe(true);
    expect(isNoindexPath("/accept-invite")).toBe(true);
    expect(isNoindexPath("/change-password")).toBe(true);
    expect(isNoindexPath("/dashboard")).toBe(true);
  });
});
