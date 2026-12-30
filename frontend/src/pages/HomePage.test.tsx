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
    expect(screen.getByRole("link", { name: strings.home.signInCta })).toHaveAttribute(
      "href",
      "/signin",
    );
    expect(screen.getByRole("link", { name: strings.home.requestAccessCta })).toHaveAttribute(
      "href",
      "/signup",
    );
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
});
