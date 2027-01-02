// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";

import { DashboardPage } from "./DashboardPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../api/dashboard", () => ({
  dashboardApi: { get: mocks.get },
}));

const adminData = {
  role: "admin",
  generated_at: "2027-01-02T00:00:00Z",
  checklist: [
    { key: "sites", done: true, count: 2, link: "/org/sites" },
    { key: "employees", done: true, count: 500, link: "/associates" },
    { key: "skills", done: true, count: 8, link: "/org/job-roles-skills" },
    { key: "shift_templates", done: true, count: 4, link: "/org/shift-templates" },
    { key: "demand", done: false, count: 0, link: "/demand" },
    { key: "forecast", done: false, count: 0, link: "/forecast" },
    { key: "published_schedule", done: true, count: 2, link: "/schedules" },
  ],
  counts: { users: 4, employees: 500, sites: 2, teams: 6, published_schedules: 2 },
  system: {
    version: "1fe7a23",
    db: { reachable: true, at_head: true },
    worker: { alive: true },
    queue: { queued: 1, running: 0, failed: 2 },
    last_backup: { finished_at: "2027-01-02T10:00:00Z" },
  },
  update: { status: "ok", enabled: true, current: "1.0.0", latest: "1.1.0" },
};

const analystData = {
  role: "analyst",
  generated_at: "2027-01-02T00:00:00Z",
  counts: { associates: 12, sites: 2, drafts: 2, pending_approvals: 5, open_shifts: 3 },
  drafts: [{ id: 7, site_name: "Bengaluru", week_start: "2027-01-04", version: 1, link: "/schedules/7" }],
  approvals: { total: 5, time_off: 2, swaps: 1, change_requests: 1, schedules: 1, link: "/approvals" },
  shortages: {
    open_shifts: 3,
    schedules: [{ schedule_id: 9, site_name: "Mumbai", week_start: "2027-01-04", open_shifts: 3, link: "/open-shifts" }],
    link: "/open-shifts",
  },
  alerts: {
    unread: 1,
    items: [{ id: 4, title: "Alert: open_shifts_above", body: "3 open shifts", link: "/insights", read_at: null }],
    link: "/insights",
  },
};

describe("DashboardPage (B25)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders admin onboarding checklist, system summary and update banner", async () => {
    mocks.get.mockResolvedValue({ ok: true, status: 200, data: adminData });
    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ display_name: "Ada Admin", role_code: "admin" }),
    });
    expect(await screen.findByRole("heading", { name: "Welcome back, Ada Admin" })).toBeInTheDocument();
    expect(await screen.findByText(strings.dashboard.onboardingTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.dashboard.stepSites)).toBeInTheDocument();
    expect(screen.getByText(strings.dashboard.stepPublished)).toBeInTheDocument();
    expect(screen.getByText(strings.dashboard.systemTitle)).toBeInTheDocument();
    expect(screen.getByText("1fe7a23")).toBeInTheDocument();
    expect(screen.getByText(strings.dashboard.updateAvailableTitle)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: strings.dashboard.quickActionUsers })).toHaveAttribute("href", "/users");
  });

  it("renders analyst drafts, approvals, shortages and active alerts with deep links", async () => {
    mocks.get.mockResolvedValue({ ok: true, status: 200, data: analystData });
    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ display_name: "Annie Analyst", role_code: "analyst" }),
    });
    expect((await screen.findAllByText(strings.dashboard.analystDraftsTitle)).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: strings.dashboard.viewSchedule })).toHaveAttribute("href", "/schedules/7");
    expect(screen.getAllByRole("link", { name: strings.dashboard.analystApprovalsCta })[0]).toHaveAttribute("href", "/approvals");
    expect(screen.getAllByRole("link", { name: strings.dashboard.analystShortagesCta })[0]).toHaveAttribute("href", "/open-shifts");
    expect(screen.getAllByRole("link", { name: strings.dashboard.analystAlertsCta })[0]).toHaveAttribute("href", "/insights");
    expect(screen.getByText("Alert: open_shifts_above")).toBeInTheDocument();
    expect(screen.queryByText(strings.dashboard.onboardingTitle)).not.toBeInTheDocument();
  });

  it("shows a load error when the dashboard request fails", async () => {
    mocks.get.mockResolvedValue({ ok: false, status: 500, error: { detail: "boom" } });
    renderWithRouter(<DashboardPage />, {
      initialPath: "/dashboard",
      user: makeUser({ role_code: "admin" }),
    });
    expect(await screen.findByText(strings.dashboard.loadError)).toBeInTheDocument();
  });
});
