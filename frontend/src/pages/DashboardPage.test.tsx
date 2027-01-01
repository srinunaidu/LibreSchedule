// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";

import { DashboardPage } from "./DashboardPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  listUsers: vi.fn(),
  listSignupRequests: vi.fn(),
  listEmployees: vi.fn(),
  holidaysList: vi.fn(),
  orgList: vi.fn(),
  setupStatus: vi.fn(),
  apiGet: vi.fn(),
}));

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    api: {
      ...actual.api,
      listUsers: mocks.listUsers,
      listSignupRequests: mocks.listSignupRequests,
    },
  };
});

vi.mock("../api/client", () => ({
  apiClient: { GET: mocks.apiGet },
}));

vi.mock("../api/workforce", () => ({
  workforceApi: { listEmployees: mocks.listEmployees },
}));

vi.mock("../api/holidays", () => ({
  holidaysApi: { list: mocks.holidaysList },
}));

vi.mock("../api/org", () => ({
  orgApi: { list: mocks.orgList },
}));

vi.mock("../api/setup", () => ({
  setupApi: { status: mocks.setupStatus },
}));

function ok<T>(data: T) {
  return { ok: true, status: 200, data };
}

describe("DashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listUsers.mockResolvedValue(
      ok({
        items: [
          { id: 1, active: true },
          { id: 2, active: false },
          { id: 3, active: false },
        ],
        total: 3,
        page: 1,
        page_size: 100,
      }),
    );
    mocks.listSignupRequests.mockResolvedValue(
      ok({ items: [{ id: 9 }], total: 4, page: 1, page_size: 1 }),
    );
    mocks.listEmployees.mockResolvedValue(
      ok({ items: [{ id: 1 }], total: 12, page: 1, page_size: 1 }),
    );
    mocks.apiGet.mockResolvedValue({
      data: { items: [{ id: 1 }, { id: 2 }] },
    });
    mocks.holidaysList.mockResolvedValue(
      ok({ items: [{ id: 1 }], total: 7, page: 1, page_size: 1 }),
    );
    mocks.orgList.mockResolvedValue(
      ok({ items: [{ id: 1 }], total: 5, page: 1, page_size: 1 }),
    );
    mocks.setupStatus.mockResolvedValue(ok({ configured: true, setup_completed: true, has_sites: true }));
  });

  it("renders live KPI cards and quick actions for an admin", async () => {
    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ display_name: "Ada Admin", role_code: "admin" }),
    });

    expect(
      await screen.findByRole("heading", { name: "Welcome back, Ada Admin" }),
    ).toBeInTheDocument();

    expect(await screen.findByText(strings.dashboard.statUsers)).toBeInTheDocument();
    expect(await screen.findByText(strings.dashboard.statPendingSignups)).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    // Active users = only the single active row.
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: strings.dashboard.quickActionUsers })).toHaveAttribute(
      "href",
      "/users",
    );
  });

  it("shows the setup checklist when the org is not configured", async () => {
    mocks.setupStatus.mockResolvedValue(ok({ configured: false, setup_completed: false, has_sites: false }));

    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ role_code: "admin" }),
    });

    expect(await screen.findByText(strings.dashboard.setupTitle)).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: strings.dashboard.setupCta });
    expect(links.length).toBeGreaterThan(0);
    expect(links[0]).toHaveAttribute("href", "/setup");
  });

  it("hides admin-only metrics for analysts", async () => {
    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ role_code: "analyst" }),
    });

    expect(await screen.findByText(strings.dashboard.statAssociates)).toBeInTheDocument();
    expect(screen.queryByText(strings.dashboard.statUsers)).not.toBeInTheDocument();
    expect(mocks.listUsers).not.toHaveBeenCalled();
  });

  it("degrades gracefully when a metric request fails", async () => {
    mocks.listEmployees.mockResolvedValue({ ok: false, status: 500, error: { detail: "boom" } });

    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ role_code: "analyst" }),
    });

    expect(await screen.findByText(strings.dashboard.loadError)).toBeInTheDocument();
  });
});
