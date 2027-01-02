// SPDX-License-Identifier: Apache-2.0
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeUser, renderWithRouter } from "../test/testUtils";
import { ImportLink } from "./ImportLink";

describe("ImportLink (Admin-only)", () => {
  it("renders for admin with preselected import type", () => {
    renderWithRouter(<ImportLink type="holidays" />, {
      initialPath: "/holidays",
      user: makeUser({ role_code: "admin" }),
    });
    const link = screen.getByRole("link", { name: "Import data" });
    expect(link).toHaveAttribute("href", "/imports?type=holidays");
  });

  it("is hidden for analyst and ess", () => {
    for (const role_code of ["analyst", "ess"] as const) {
      const { view } = renderWithRouter(<ImportLink type="sites" />, {
        initialPath: "/",
        user: makeUser({ role_code }),
      });
      expect(screen.queryByRole("link", { name: "Import data" })).not.toBeInTheDocument();
      view.unmount();
    }
  });
});
