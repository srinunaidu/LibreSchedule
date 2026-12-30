// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router";

import { RequireAuth } from "./guards";
import { ChangePasswordPage } from "../pages/ChangePasswordPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({ changePassword: vi.fn() }));

vi.mock("../api", () => ({
  api: { changePassword: mocks.changePassword },
  asRoleCode: (code: string) => code,
  ROLE_HOME: { admin: "/dashboard", analyst: "/dashboard", ess: "/my-schedule" },
  ROLES: ["admin", "analyst", "ess"],
}));

const forced = makeUser({ must_change_password: true });

describe("forced password change gate (AC-B03-5/6)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("blocks a must_change_password user from every other route", async () => {
    const routes = (
      <Routes>
        <Route path="/signin" element={<div>signin page</div>} />
        <Route
          element={
            <RequireAuth>
              <Outlet />
            </RequireAuth>
          }
        >
          <Route path="/users" element={<div>users page</div>} />
        </Route>
        <Route path="/change-password" element={<div>change password page</div>} />
      </Routes>
    );
    renderWithRouter(routes, { initialPath: "/users", user: forced });
    expect(await screen.findByText("change password page")).toBeInTheDocument();
  });

  it("lets the must_change_password user reach the wizard", async () => {
    const routes = (
      <Routes>
        <Route
          path="/change-password"
          element={
            <RequireAuth>
              <ChangePasswordPage />
            </RequireAuth>
          }
        />
        <Route path="/dashboard" element={<div>dashboard page</div>} />
      </Routes>
    );
    renderWithRouter(routes, { initialPath: "/change-password", user: forced });
    expect(
      await screen.findByText(strings.changePassword.mustChangeBanner),
    ).toBeInTheDocument();
  });

  it("lands on the role home after a successful change", async () => {
    mocks.changePassword.mockResolvedValue({
      ok: true,
      data: { ...forced, must_change_password: false },
      status: 200,
    });

    const routes = (
      <Routes>
        <Route path="/change-password" element={<ChangePasswordPage />} />
        <Route path="/dashboard" element={<div>dashboard page</div>} />
      </Routes>
    );
    renderWithRouter(routes, { initialPath: "/change-password", user: forced });

    fireEvent.change(screen.getByLabelText(strings.changePassword.currentPasswordLabel), {
      target: { value: "current-pass-123" },
    });
    fireEvent.change(screen.getByLabelText(strings.changePassword.newPasswordLabel), {
      target: { value: "new-password-456" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.changePassword.submit }));

    expect(mocks.changePassword).toHaveBeenCalledWith("current-pass-123", "new-password-456");
    expect(await screen.findByText("dashboard page")).toBeInTheDocument();
  });
});
