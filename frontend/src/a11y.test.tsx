// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { AppShell } from "./components/AppShell";
import { RequireAuth } from "./auth/guards";
import { SignInPage } from "./pages/SignInPage";
import { strings } from "./i18n/strings";
import { makeUser, renderWithRouter } from "./test/testUtils";

describe("accessibility basics (AC-B03-14)", () => {
  it("renders a skip link, labelled nav, and labelled controls in the shell", async () => {
    const routes = (
      <Routes>
        <Route
          element={
            <RequireAuth>
              <AppShell />
            </RequireAuth>
          }
        >
          <Route path="/dashboard" element={<div>dashboard page</div>} />
        </Route>
      </Routes>
    );
    renderWithRouter(routes, { initialPath: "/dashboard", user: makeUser() });

    expect(
      await screen.findByRole("link", { name: strings.common.skipToContent }),
    ).toBeInTheDocument();
    expect(document.getElementById("main-content")).not.toBeNull();
    expect(screen.getByRole("link", { name: strings.nav.users })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: strings.topbar.openMenu }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: strings.topbar.notifications }),
    ).toBeInTheDocument();
  });

  it("labels form controls and focuses the error summary on submit", async () => {
    const routes = (
      <Routes>
        <Route path="/signin" element={<SignInPage />} />
      </Routes>
    );
    renderWithRouter(routes, { initialPath: "/signin", user: null });

    // Both fields have associated labels.
    expect(screen.getByLabelText(strings.signIn.emailLabel)).toBeInTheDocument();
    expect(screen.getByLabelText(strings.signIn.passwordLabel)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: strings.signIn.submit }));

    // The error summary appears and takes focus (AC-B03-14).
    const summary = await screen.findByRole("alert");
    expect(summary).toHaveFocus();
  });
});
