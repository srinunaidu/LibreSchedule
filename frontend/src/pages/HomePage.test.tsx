// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { HomePage } from "./HomePage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

describe("HomePage (B03a)", () => {
  it("renders product copy and sign-in/request-access CTAs", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
      </Routes>,
      { initialPath: "/", user: null },
    );

    expect(await screen.findByText(strings.home.headline)).toBeInTheDocument();
    const signInLinks = screen.getAllByRole("link", { name: strings.home.signInCta });
    expect(signInLinks.length).toBeGreaterThan(0);
    for (const link of signInLinks) {
      expect(link).toHaveAttribute("href", "/signin");
    }
    const requestLinks = screen.getAllByRole("link", { name: strings.home.requestAccessCta });
    expect(requestLinks.length).toBeGreaterThan(0);
    for (const link of requestLinks) {
      expect(link).toHaveAttribute("href", "/signup");
    }
  });

  it("redirects an authenticated user to their role home", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/dashboard" element={<div>dashboard</div>} />
      </Routes>,
      { initialPath: "/", user: makeUser({ role_code: "admin" }) },
    );

    expect(await screen.findByText("dashboard")).toBeInTheDocument();
  });

  it("renders landing nav with anchor links and brand", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
      </Routes>,
      { initialPath: "/", user: null },
    );

    await screen.findByText(strings.home.headline);
    expect(screen.getByRole("link", { name: strings.app.name })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: strings.landing.navFeatures })).toHaveAttribute(
      "href",
      "#features",
    );
    expect(screen.getByRole("link", { name: strings.landing.navHowItWorks })).toHaveAttribute(
      "href",
      "#how-it-works",
    );
  });

  it("renders hero, stats, features, trust, how-it-works, FAQ, CTA band, and footer", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
      </Routes>,
      { initialPath: "/", user: null },
    );

    await screen.findByText(strings.home.headline);
    expect(screen.getByText(strings.home.intro)).toBeInTheDocument();

    // Stats strip
    for (const label of [
      strings.landing.statStaffValue,
      strings.landing.statInstallValue,
      strings.landing.statRolesValue,
      strings.landing.statOpenSourceValue,
    ]) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }

    // Trust / operations section
    expect(screen.getByText(strings.landing.trustTitle)).toBeInTheDocument();
    for (const label of [
      strings.home.trustSelfHosted,
      strings.home.trustOpenSource,
      strings.home.trustSingleTenant,
      strings.home.trustData,
      strings.home.trustNoPayroll,
    ]) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }

    // Features (6)
    for (const title of [
      strings.home.featureForecastTitle,
      strings.home.featureScheduleTitle,
      strings.home.featureEssTitle,
      strings.home.featureReportsTitle,
      strings.home.featureImportTitle,
      strings.home.featureAdminTitle,
    ]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }

    // How it works
    expect(screen.getByText(strings.landing.howTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.howStep1Title)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.howStep2Title)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.howStep3Title)).toBeInTheDocument();

    // FAQ
    expect(screen.getByText(strings.landing.faqTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.faq1Q)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.faq5Q)).toBeInTheDocument();

    // Bottom CTA
    expect(screen.getByText(strings.landing.ctaTitle)).toBeInTheDocument();

    // Footer with GitHub link
    const sourceLink = screen.getByRole("link", { name: strings.landing.footerSource });
    expect(sourceLink).toHaveAttribute("href", "https://github.com/srinunaidu/LibreSchedule");
    expect(sourceLink).toHaveAttribute("target", "_blank");
    expect(screen.getByText(strings.landing.footerLicense)).toBeInTheDocument();
    expect(screen.getByText(strings.landing.footerDocs)).toBeInTheDocument();
  });

  it("uses decorative SVGs that are aria-hidden", async () => {
    const { view } = renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
      </Routes>,
      { initialPath: "/", user: null },
    );

    await screen.findByText(strings.home.headline);
    const svgs = view.container.querySelectorAll("svg");
    expect(svgs.length).toBeGreaterThan(0);
    for (const svg of svgs) {
      expect(svg.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("exposes landmarks and heading hierarchy", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<HomePage />} />
      </Routes>,
      { initialPath: "/", user: null },
    );

    await screen.findByText(strings.home.headline);
    expect(screen.getByRole("banner")).toBeInTheDocument(); // header
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toBeInTheDocument(); // footer
    const h1 = screen.getByRole("heading", { level: 1, name: strings.home.headline });
    expect(h1).toBeInTheDocument();
    // section headings
    expect(screen.getByRole("heading", { level: 2, name: strings.landing.featuresTitle })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: strings.landing.trustTitle })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: strings.landing.howTitle })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: strings.landing.faqTitle })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: strings.landing.ctaTitle })).toBeInTheDocument();
  });
});
