// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { ComparePage } from "./ComparePage";
import { PublicDocsPage } from "./PublicDocsPage";
import { strings } from "../i18n/strings";
import { renderWithRouter } from "../test/testUtils";

describe("public comparison and docs pages", () => {
  it("renders truthful comparison table and fit guidance", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/compare" element={<ComparePage />} />
      </Routes>,
      { initialPath: "/compare", user: null },
    );
    expect(await screen.findByRole("heading", { level: 1, name: strings.compare.title })).toBeInTheDocument();
    expect(screen.getByText(strings.compare.rowScheduling)).toBeInTheDocument();
    expect(screen.getByText(strings.compare.truthForTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.compare.truthNotTitle)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: strings.compare.ctaSecondary })).toHaveAttribute("href", "/docs");
  });

  it("renders docs quickstart, install and offline commands", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/docs" element={<PublicDocsPage />} />
      </Routes>,
      { initialPath: "/docs", user: null },
    );
    expect(await screen.findByRole("heading", { level: 1, name: strings.publicDocs.title })).toBeInTheDocument();
    expect(screen.getByText(strings.publicDocs.quickstartTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.publicDocs.installCmd)).toBeInTheDocument();
    expect(screen.getByText(strings.publicDocs.offlineCmd)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: strings.publicDocs.guideApi })).toHaveAttribute(
      "href",
      "https://github.com/srinunaidu/LibreSchedule/blob/main/docs/api.md",
    );
  });
});
