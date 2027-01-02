// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";

import { DemandGridPage } from "./DemandGridPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  listOrg: vi.fn(),
  listDemand: vi.fn(),
  bulkUpsert: vi.fn(),
  copyWeek: vi.fn(),
  listHolidays: vi.fn(),
}));

vi.mock("../api/org", () => ({
  orgApi: { list: mocks.listOrg },
}));

vi.mock("../api/demand", () => ({
  demandApi: {
    list: mocks.listDemand,
    bulkUpsert: mocks.bulkUpsert,
    copyWeek: mocks.copyWeek,
    listIntervals: vi.fn().mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0, page: 1, page_size: 100 } }),
    bulkUpsertIntervals: vi.fn().mockResolvedValue({ ok: true, status: 200, data: { created: 0, updated: 0, skipped: 0, total: 0 } }),
    generateIntervals: vi.fn().mockResolvedValue({ ok: true, status: 200, data: { created: 0, updated: 0, skipped: 0, total: 0, site_id: 1, team_id: 20, date_from: "2026-01-05", date_to: "2026-01-11", interval_minutes: 60, source_rows: 0, generated_rows: 0, skipped_no_window: [], dry_run: true } }),
    listTemplates: vi.fn().mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0, page: 1, page_size: 100 } }),
    createTemplate: vi.fn(),
    updateTemplate: vi.fn(),
    archiveTemplate: vi.fn(),
    applyTemplate: vi.fn(),
  },
}));

vi.mock("../api/holidays", () => ({
  holidaysApi: { list: mocks.listHolidays },
}));

describe("DemandGridPage (B14)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listOrg.mockImplementation((resource: string) => {
      if (resource === "sites") {
        return Promise.resolve({
          ok: true,
          status: 200,
          data: { items: [{ id: 1, name: "Main", code: "MAIN" }], total: 1, page: 1, page_size: 200 },
        });
      }
      if (resource === "job-roles") {
        return Promise.resolve({
          ok: true,
          status: 200,
          data: { items: [{ id: 10, name: "Nurse", code: "NURSE" }], total: 1, page: 1, page_size: 200 },
        });
      }
      if (resource === "teams") {
        return Promise.resolve({
          ok: true,
          status: 200,
          data: { items: [{ id: 20, name: "Ward A", code: "WARD_A", site_id: 1 }], total: 1, page: 1, page_size: 200 },
        });
      }
      if (resource === "shift-blocks") {
        return Promise.resolve({
          ok: true,
          status: 200,
          data: { items: [{ id: 30, name: "Morning", code: "AM", site_id: 1 }], total: 1, page: 1, page_size: 200 },
        });
      }
      return Promise.resolve({ ok: true, status: 200, data: { items: [], total: 0, page: 1, page_size: 200 } });
    });
    mocks.listDemand.mockResolvedValue({
      ok: true,
      status: 200,
      data: { items: [], total: 0, page: 1, page_size: 100 },
    });
    mocks.listHolidays.mockResolvedValue({
      ok: true,
      status: 200,
      data: { items: [], total: 0, page: 1, page_size: 100 },
    });
  });

  it("renders demand grid for analyst", async () => {
    renderWithRouter(<DemandGridPage />, { user: makeUser({ role_code: "analyst", email: "a@example.com" }) });
    expect(await screen.findByText(strings.demand.title)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Nurse")).toBeInTheDocument();
    }, { timeout: 3000 });
    expect(screen.getByRole("button", { name: strings.demand.saveChanges })).toBeInTheDocument();
  });

  it("shows forbidden state on 403", async () => {
    mocks.listDemand.mockResolvedValueOnce({ ok: false, status: 403, error: { status: 403 } });
    renderWithRouter(<DemandGridPage />, { user: makeUser({ role_code: "ess", email: "e@example.com" }) });
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(strings.demand.forbidden);
    }, { timeout: 3000 });
  });
});

  it("shows hourly mode toggle and generate action", async () => {
    renderWithRouter(<DemandGridPage />, { user: makeUser({ role_code: "admin", email: "admin@example.com" }) });
    expect(await screen.findByText(strings.demand.title)).toBeInTheDocument();
    const viewSelect = await screen.findByDisplayValue("Daily");
    expect(viewSelect).toBeInTheDocument();
    // switch to hourly
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(viewSelect, { target: { value: "hourly" } });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Generate hourly" })).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Preview generate" })).toBeInTheDocument();
  });
