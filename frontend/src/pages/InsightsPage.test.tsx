// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { InsightsPage } from "./InsightsPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  overview: vi.fn(),
  myFairness: vi.fn(),
  rules: vi.fn(),
  createRule: vi.fn(),
  updateRule: vi.fn(),
  deleteRule: vi.fn(),
  alerts: vi.fn(),
  evaluate: vi.fn(),
  markRead: vi.fn(),
}));

vi.mock("../api/insights", () => ({
  insightsApi: {
    overview: mocks.overview,
    myFairness: mocks.myFairness,
    rules: mocks.rules,
    createRule: mocks.createRule,
    updateRule: mocks.updateRule,
    deleteRule: mocks.deleteRule,
    alerts: mocks.alerts,
    evaluate: mocks.evaluate,
  },
}));

vi.mock("../api/notifications", () => ({
  notificationsApi: { markRead: mocks.markRead },
}));

const overviewData = {
  date_from: "2026-12-06",
  date_to: "2027-01-30",
  generated_at: "2027-01-02T00:00:00Z",
  scope: { site_id: null, team_id: null },
  forecast_accuracy: {
    evaluations: 4,
    mae: 1.5,
    wmape: 21.43,
    bias: 0.5,
    wmape_trend: { first_wmape: 25, last_wmape: 16.67, change: -8.33, direction: "down" },
    by_site: [{ site_id: 1, site_name: "Bengaluru", wmape: 21.43 }],
  },
  demand_variability: {
    points: 4,
    mean: 25,
    stddev: 11.18,
    cv: 0.45,
    trend_slope: 10,
    trend_direction: "up",
    change_pct: 300,
    first_value: 10,
    last_value: 40,
    series: [{ date: "2027-01-01", required_headcount: 10 }, { date: "2027-01-02", required_headcount: 40 }],
    by_site: [{ site_id: 1, site_name: "Bengaluru", mean: 25, stddev: 11.18 }],
  },
  fairness: {
    employees: 2,
    hours_spread: 8,
    weekend_shift_spread: 1,
    night_shift_spread: 1,
    overtime_hours_spread: 0,
    average_hours: 12,
    average_weekend_shifts: 0.5,
    average_night_shifts: 0.5,
    average_overtime_hours: 0,
    solver: { runs: 1, fairness_spread: { weekends: 1 }, stability_pct: 90 },
    by_site: [{ site_id: 1, site_name: "Bengaluru", hours_spread: 8 }],
  },
  trends: [
    { metric: "demand_headcount", direction: "up", trend_slope: 10, change_pct: 300 },
    { metric: "forecast_wmape", direction: "down", change: -8.33 },
  ],
};

describe("InsightsPage (B24)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/org/sites")) {
        return { ok: true, json: async () => ({ items: [{ id: 1, name: "Bengaluru" }] }) } as unknown as Response;
      }
      if (url.includes("/api/v1/org/teams")) {
        return { ok: true, json: async () => ({ items: [{ id: 2, name: "Ops", site_id: 1 }] }) } as unknown as Response;
      }
      return { ok: false, json: async () => ({}) } as unknown as Response;
    }));
    mocks.overview.mockResolvedValue({ ok: true, status: 200, data: overviewData });
    mocks.rules.mockResolvedValue({
      ok: true,
      status: 200,
      data: { items: [{ id: 5, kind: "open_shifts_above", scope: {}, threshold: 2, enabled: true, updated_by: 1, updated_at: null }] },
    });
    mocks.alerts.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        items: [{ id: 11, title: "Alert: open_shifts_above", body: "3 open shifts", link: "/insights", payload: {}, read_at: null, created_at: "2027-01-02T00:00:00Z" }],
        unread_count: 1,
      },
    });
    mocks.createRule.mockResolvedValue({ ok: true, status: 201, data: { id: 6, kind: "forecast_wmape_above", scope: {}, threshold: 10, enabled: true, updated_by: 1, updated_at: null } });
    mocks.updateRule.mockResolvedValue({ ok: true, status: 200, data: {} });
    mocks.deleteRule.mockResolvedValue({ ok: true, status: 204, data: undefined });
    mocks.evaluate.mockResolvedValue({ ok: true, status: 202, data: { id: 3, kind: "alerts.evaluate", status: "queued" } });
  });

  it("renders metrics, rules, alert feed and creates a rule for admin", async () => {
    renderWithRouter(<InsightsPage />, {
      initialPath: "/insights",
      user: makeUser({ role_code: "admin" }),
    });
    expect(await screen.findByText(strings.insights.forecastTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.insights.demandTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.insights.fairnessTitle)).toBeInTheDocument();
    expect(screen.getAllByText("21.43").length).toBeGreaterThan(0);
    expect(screen.getAllByText(strings.insights.kindOpenShiftsAbove).length).toBeGreaterThan(0);
    expect(screen.getByText("Alert: open_shifts_above")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(strings.insights.kind), {
      target: { value: "forecast_wmape_above" },
    });
    fireEvent.change(screen.getByLabelText(strings.insights.threshold), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: strings.insights.saveRule }));
    await waitFor(() =>
      expect(mocks.createRule).toHaveBeenCalledWith(
        expect.objectContaining({ kind: "forecast_wmape_above", threshold: 10, enabled: true }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: strings.insights.evaluateNow }));
    await waitFor(() => expect(mocks.evaluate).toHaveBeenCalled());
  });

  it("shows rules read-only for managers", async () => {
    renderWithRouter(<InsightsPage />, {
      initialPath: "/insights",
      user: makeUser({ role_code: "manager" }),
    });
    expect(await screen.findByText(strings.insights.rulesReadOnly)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: strings.insights.saveRule })).not.toBeInTheDocument();
  });
});
