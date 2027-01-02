// SPDX-License-Identifier: Apache-2.0
import { strings } from "../i18n/strings";

export const DEFAULT_PUBLIC_BASE_URL = "https://openschedule.in";

export const SEO_TITLE = "OpenSchedule — Self-hosted workforce scheduling";
export const SEO_DESCRIPTION =
  "OpenSchedule is an open-source, self-hosted shift scheduling platform. Forecast demand, build fair schedules, and give staff self-service and reporting.";

export const PRIVATE_ROUTE_PREFIXES = [
  "/dashboard",
  "/my-schedule",
  "/my-availability",
  "/me/",
  "/associates",
  "/org/",
  "/holidays",
  "/demand",
  "/forecast",
  "/schedules",
  "/reports",
  "/insights",
  "/settings",
  "/time-off",
  "/approvals",
  "/open-shifts",
  "/audit-log",
  "/imports",
  "/system-status",
  "/users",
  "/admin/",
  "/setup",
  "/backups",
  "/home",
  "/change-password",
  "/403",
  "/404",
  "/500",
] as const;

export const PUBLIC_UTILITY_NOINDEX_PREFIXES = [
  "/signin",
  "/forgot-password",
  "/accept-invite",
  "/accept-reset",
] as const;

export function isPrivatePath(pathname: string): boolean {
  return PRIVATE_ROUTE_PREFIXES.some((prefix) => {
    if (prefix.endsWith("/")) {
      return pathname === prefix.slice(0, -1) || pathname.startsWith(prefix);
    }
    return pathname === prefix || pathname.startsWith(prefix + "/");
  });
}

export function isNoindexPath(pathname: string): boolean {
  if (isPrivatePath(pathname)) return true;
  return PUBLIC_UTILITY_NOINDEX_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(prefix + "/"),
  );
}

export function faqItems(): Array<{ question: string; answer: string }> {
  return [
    { question: strings.landing.faq1Q, answer: strings.landing.faq1A },
    { question: strings.landing.faq2Q, answer: strings.landing.faq2A },
    { question: strings.landing.faq3Q, answer: strings.landing.faq3A },
    { question: strings.landing.faq4Q, answer: strings.landing.faq4A },
    { question: strings.landing.faq5Q, answer: strings.landing.faq5A },
  ];
}

export function buildFaqJsonLd() {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: faqItems().map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: {
        "@type": "Answer",
        text: item.answer,
      },
    })),
  };
}

export function buildSoftwareApplicationJsonLd(baseUrl: string) {
  return {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: "OpenSchedule",
    applicationCategory: "BusinessApplication",
    operatingSystem: "Linux (Docker)",
    offers: {
      "@type": "Offer",
      price: 0,
      priceCurrency: "USD",
    },
    isAccessibleForFree: true,
    description: SEO_DESCRIPTION,
    url: baseUrl,
    featureList: [
      "Demand forecasting",
      "Fair schedule generation",
      "Employee self-service",
      "Shift swaps and time off",
      "Reporting and insights",
      "CSV and XLSX import",
    ],
  };
}

export function buildOrganizationJsonLd(baseUrl: string) {
  return {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "OpenSchedule",
    url: baseUrl,
    logo: `${baseUrl}/favicon.png`,
    sameAs: [
      "https://github.com/srinunaidu/LibreSchedule",
      "https://discord.gg/mjJUwZjWEw",
    ],
  };
}

export function buildWebSiteJsonLd(baseUrl: string) {
  return {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: "OpenSchedule",
    url: baseUrl,
  };
}

export function buildJsonLdGraph(baseUrl: string) {
  // Return individual JSON-LD objects (to be rendered as separate script tags or @graph)
  return [
    buildSoftwareApplicationJsonLd(baseUrl),
    buildOrganizationJsonLd(baseUrl),
    buildWebSiteJsonLd(baseUrl),
    buildFaqJsonLd(),
  ];
}
