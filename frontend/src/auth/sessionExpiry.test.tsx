// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { act, screen } from "@testing-library/react";
import { Route, Routes, useSearchParams } from "react-router";

import { RequireAuth } from "./guards";
import { notifyUnauthorized } from "./session";
import { SignInPage } from "../pages/SignInPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

function NextProbe() {
  const [params] = useSearchParams();
  return <div>next={params.get("next")}</div>;
}

const routes = (
  <Routes>
    <Route
      path="/signin"
      element={
        <>
          <SignInPage />
          <NextProbe />
        </>
      }
    />
    <Route
      path="/dashboard"
      element={
        <RequireAuth>
          <div>dashboard page</div>
        </RequireAuth>
      }
    />
  </Routes>
);

describe("session expiry (AC-B03-12)", () => {
  it("redirects to sign-in with a session-expired notice and return path on any 401", async () => {
    renderWithRouter(routes, { initialPath: "/dashboard", user: makeUser() });
    expect(await screen.findByText("dashboard page")).toBeInTheDocument();

    act(() => notifyUnauthorized());

    expect(await screen.findByText(strings.signIn.sessionExpired)).toBeInTheDocument();
    expect(screen.getByText("next=/dashboard")).toBeInTheDocument();
  });
});
