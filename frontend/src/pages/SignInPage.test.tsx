// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { SignInPage } from "./SignInPage";
import { strings } from "../i18n/strings";
import { renderWithRouter } from "../test/testUtils";

describe("SignInPage", () => {
  it("renders sign-in form with helper links and clear labels", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/signin" element={<SignInPage />} />
      </Routes>,
      { initialPath: "/signin", user: null },
    );

    expect(await screen.findByRole("heading", { name: strings.signIn.title })).toBeInTheDocument();
    expect(screen.getByText(strings.signIn.subtitle)).toBeInTheDocument();
    expect(screen.getByLabelText(strings.signIn.emailLabel)).toBeInTheDocument();
    expect(screen.getByLabelText(strings.signIn.passwordLabel)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: strings.signIn.submit })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: strings.signIn.forgotPassword })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
    expect(screen.getByRole("link", { name: strings.signIn.requestAccess })).toHaveAttribute(
      "href",
      "/signup",
    );
  });

  it("shows a password visibility toggle", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/signin" element={<SignInPage />} />
      </Routes>,
      { initialPath: "/signin", user: null },
    );

    const toggle = await screen.findByRole("button", { name: strings.signIn.showPassword });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
  });
});
