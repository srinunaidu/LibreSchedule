// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Outlet, Route, Routes, useSearchParams } from "react-router";

import { RequireAuth, buildSignInUrl, roleHome } from "./guards";
import { makeUser, renderWithRouter } from "../test/testUtils";

function SignInProbe() {
  const [params] = useSearchParams();
  return <div>signin next={params.get("next")}</div>;
}

const routes = (
  <Routes>
    <Route path="/signin" element={<SignInProbe />} />
    <Route
      element={
        <RequireAuth>
          <Outlet />
        </RequireAuth>
      }
    >
      <Route path="/users" element={<div>users page</div>} />
      <Route path="/dashboard" element={<div>dashboard page</div>} />
    </Route>
  </Routes>
);

describe("RequireAuth (AC-B03-2)", () => {
  it("redirects unauthenticated access to sign-in with the intended path", async () => {
    renderWithRouter(routes, { initialPath: "/users", user: null });
    expect(await screen.findByText("signin next=/users")).toBeInTheDocument();
  });

  it("renders protected content for an authenticated user", async () => {
    renderWithRouter(routes, { initialPath: "/users", user: makeUser() });
    expect(await screen.findByText("users page")).toBeInTheDocument();
  });
});

describe("buildSignInUrl", () => {
  it("restores a relative intended path", () => {
    expect(buildSignInUrl("/users")).toBe("/signin?next=%2Fusers");
  });
  it("ignores off-origin and empty paths", () => {
    expect(buildSignInUrl("//evil.example.com")).toBe("/signin");
    expect(buildSignInUrl(null)).toBe("/signin");
    expect(buildSignInUrl("/")).toBe("/signin");
  });
});

describe("roleHome (AC-B03-3)", () => {
  it("maps Admin/Analyst to the dashboard and ESS to my schedule", () => {
    expect(roleHome("admin")).toBe("/dashboard");
    expect(roleHome("analyst")).toBe("/dashboard");
    expect(roleHome("ess")).toBe("/my-schedule");
  });
});
