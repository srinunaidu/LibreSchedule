// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { ReportsPage } from "./ReportsPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  exportCsv: vi.fn(),
  listRuns: vi.fn(),
  enqueueRun: vi.fn(),
  analyticsOverview: vi.fn(),
  downloadRun: vi.fn(),
  listSchedules: vi.fn(),
  createSchedule: vi.fn(),
  runNow: vi.fn(),
  updateSchedule: vi.fn(),
  removeSchedule: vi.fn(),
}));

vi.mock("../api/reports", () => ({
  reportsApi: {
    get: mocks.get,
    exportCsv: mocks.exportCsv,
    listRuns: mocks.listRuns,
    enqueueRun: mocks.enqueueRun,
    analyticsOverview: mocks.analyticsOverview,
    downloadRun: mocks.downloadRun,
  },
}));

vi.mock("../api/jobSchedules", () => ({
  jobSchedulesApi: {
    list: mocks.listSchedules,
    create: mocks.createSchedule,
    runNow: mocks.runNow,
    update: mocks.updateSchedule,
    remove: mocks.removeSchedule,
  },
}));

describe("ReportsPage (B20)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/org/sites")) {
        return { ok: true, json: async () => ({ items: [{ id: 1, name: "Main" }], total: 1, page: 1, page_size: 100 }) } as unknown as Response;
      }
      if (url.includes("/api/v1/org/teams")) {
        return { ok: true, json: async () => ({ items: [{ id: 10, name: "Team A", site_id: 1 }], total: 1, page: 1, page_size: 200 }) } as unknown as Response;
      }
      return { ok: false, json: async () => ({}) } as unknown as Response;
    }));
    mocks.get.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        items: [
          { date: "2026-01-05", required_headcount: 3, assigned_headcount: 2, open_shift_count: 1, coverage_pct: 66.67 },
        ],
        total: 1,
        page: 1,
        page_size: 50,
        summary: { required_headcount: 3, assigned_headcount: 2, open_shift_count: 1, coverage_pct: 66.67 },
      },
    });
    mocks.listRuns.mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0, limit: 20, offset: 0 } });
    mocks.listSchedules.mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0, limit: 100, offset: 0 } });
    mocks.exportCsv.mockResolvedValue(undefined);
    mocks.analyticsOverview.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        date_from: "2026-01-01",
        date_to: "2026-01-14",
        generated_at: "2026-01-02T00:00:00Z",
        items: [
          {
            site_id: 1,
            site_code: "MAIN",
            site_name: "Main",
            employees: 500,
            teams: 3,
            published_schedules: 2,
            assignments: 10,
            assigned_shifts: 8,
            open_shifts: 2,
            fill_rate_pct: 80,
            scheduled_hours: 64,
            overtime_hours: 2,
            absence_days: 1,
          },
        ],
        totals: {
          employees: 500,
          teams: 3,
          published_schedules: 2,
          assignments: 10,
          assigned_shifts: 8,
          open_shifts: 2,
          fill_rate_pct: 80,
          scheduled_hours: 64,
          overtime_hours: 2,
          absence_days: 1,
        },
      },
    });
  });

  it("renders report tabs, summary and table rows", async () => {
    renderWithRouter(<ReportsPage />, {
      initialPath: "/reports",
      user: makeUser({ role_code: "admin" }),
    });

    expect(screen.getByText(strings.reports.title)).toBeInTheDocument();
    await waitFor(() => expect(mocks.get).toHaveBeenCalled());
    expect(screen.getByText(strings.reports.tabFillRate)).toBeInTheDocument();
    expect(screen.getByText(strings.reports.exportCsv)).toBeInTheDocument();
    // summary value renders when report loads
    await waitFor(() => expect(screen.getAllByText(/66\.67%|2/).length).toBeGreaterThan(0));
    expect(screen.getByText(strings.reports.analyticsTitle)).toBeInTheDocument();
    await waitFor(() => expect(mocks.analyticsOverview).toHaveBeenCalled());
  });

  it("exports XLSX when the format is selected", async () => {
    renderWithRouter(<ReportsPage />, {
      initialPath: "/reports",
      user: makeUser({ role_code: "admin" }),
    });
    await waitFor(() => expect(mocks.get).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText(strings.reports.exportFormat), {
      target: { value: "xlsx" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.reports.exportXlsx }));
    await waitFor(() =>
      expect(mocks.exportCsv).toHaveBeenCalledWith(
        "coverage",
        expect.objectContaining({ site_id: 1 }),
        "xlsx",
      ),
    );
  });
});
