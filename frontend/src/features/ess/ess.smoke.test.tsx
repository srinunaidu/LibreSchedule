// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { SwapsPlaceholderPage } from "../../pages/SwapsPlaceholderPage";
import { NotificationsPage } from "../../pages/NotificationsPage";
import { ProfilePage } from "../../pages/ProfilePage";
import { strings } from "../../i18n/strings";
import { makeUser, renderWithRouter } from "../../test/testUtils";

describe("B21 ESS smoke", () => {
  it("renders swaps page (B22)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/me/swap-requests")) {
          return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (url.includes("/api/v1/me/open-shifts")) {
          return new Response(JSON.stringify({ open_shifts: [], giveaways: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        return new Response(JSON.stringify({ detail: "not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
      }) as unknown as typeof fetch,
    );
    renderWithRouter(
      <Routes>
        <Route path="/me/swaps" element={<SwapsPlaceholderPage />} />
      </Routes>,
      { initialPath: "/me/swaps", user: makeUser({ role_code: "ess" }) },
    );
    expect(await screen.findByText(strings.swaps.title)).toBeInTheDocument();
    expect(await screen.findByText(strings.swaps.emptyMine)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders notifications inbox", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ items: [], next_cursor: null, unread_count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ) as unknown as typeof fetch,
    );
    renderWithRouter(
      <Routes>
        <Route path="/me/notifications" element={<NotificationsPage />} />
      </Routes>,
      { initialPath: "/me/notifications", user: makeUser({ role_code: "ess" }) },
    );
    expect(await screen.findByText(strings.notifications.emptyTitle)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders profile page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            id: 1, email: "ess@example.com", display_name: "Ess", role_code: "ess",
            active: true, must_change_password: false, external_subject: null,
            last_login_at: null, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ) as unknown as typeof fetch,
    );
    renderWithRouter(
      <Routes>
        <Route path="/me/profile" element={<ProfilePage />} />
      </Routes>,
      { initialPath: "/me/profile", user: makeUser({ role_code: "ess" }) },
    );
    expect(await screen.findByText(strings.profile.title)).toBeInTheDocument();
    expect(await screen.findByDisplayValue("ess@example.com")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
