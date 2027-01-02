// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";

import { ScheduleAuditPage } from "./ScheduleAuditPage";
import { strings } from "../i18n/strings";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  exportUrl: vi.fn((filters: Record<string, unknown>) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(filters)) {
      if (v !== undefined && v !== null) q.set(k, String(v));
    }
    return `/api/v1/admin/schedule-audit/export?${q.toString()}`;
  }),
}));

vi.mock("../api/scheduleAudit", () => ({
  scheduleAuditApi: { list: mocks.list, exportUrl: mocks.exportUrl },
}));

const entry = {
  id: 1,
  created_at: "2027-01-02T10:00:00Z",
  schedule_id: 5,
  site_id: 2,
  week_start: "2099-01-05",
  assignment_id: 11,
  edit_date: "2099-01-05",
  action: "assignment.update",
  reason: "Manager cover",
  before: { locked: false },
  after: { locked: true },
  actor_user_id: 9,
  actor_role: "manager",
  actor_email: "manager@example.com",
  ip: "10.0.0.1",
  user_agent: "test",
  request_id: "req-1",
};

function ok(data: unknown) {
  return { ok: true as const, status: 200, data };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/admin/schedule-audit?schedule_id=5"]}>
      <Routes>
        <Route path="/admin/schedule-audit" element={<ScheduleAuditPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ScheduleAuditPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.list.mockResolvedValue(
      ok({ items: [entry], total: 1, page: 1, page_size: 50 }),
    );
  });

  it("loads the complete audit filtered by schedule from the URL", async () => {
    renderPage();
    expect(await screen.findByText("assignment.update")).toBeInTheDocument();
    expect(mocks.list).toHaveBeenCalledWith({
      page: 1,
      page_size: 50,
      schedule_id: 5,
    });
    expect(screen.getByText("Manager cover")).toBeInTheDocument();
    expect(screen.getByText(/manager@example.com/)).toBeInTheDocument();
    expect(screen.getByText(/Showing 1–1 of 1/)).toBeInTheDocument();
    const exportLink = screen.getByRole("link", { name: strings.scheduleAuditPage.export });
    expect(exportLink.getAttribute("href")).toContain("schedule_id=5");
    expect(screen.getByText(/"locked": true/)).toBeInTheDocument();
  });

  it("applies action filters and clears them", async () => {
    renderPage();
    await screen.findByText("assignment.update");
    fireEvent.change(screen.getByLabelText(strings.scheduleAuditPage.action), {
      target: { value: "bulk.clear_day" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.scheduleAuditPage.apply }));
    await waitFor(() =>
      expect(mocks.list).toHaveBeenLastCalledWith({
        page: 1,
        page_size: 50,
        schedule_id: 5,
        action: "bulk.clear_day",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: strings.scheduleAuditPage.clear }));
    await waitFor(() =>
      expect(mocks.list).toHaveBeenLastCalledWith({ page: 1, page_size: 50 }),
    );
  });

  it("shows an error state when loading fails", async () => {
    mocks.list.mockResolvedValue({
      ok: false,
      status: 500,
      error: { detail: "audit unavailable" },
    });
    renderPage();
    expect(await screen.findByText("audit unavailable")).toBeInTheDocument();
  });
});
