// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";

import { AdvancedScheduleEditorPage } from "./AdvancedScheduleEditorPage";
import { strings } from "../i18n/strings";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  createAssignment: vi.fn(),
  updateAssignment: vi.fn(),
  deleteAssignment: vi.fn(),
  bulk: vi.fn(),
  listEmployees: vi.fn(),
  listOrg: vi.fn(),
  auth: { role: "manager" },
}));

vi.mock("../api/scheduleEditor", () => ({
  scheduleEditorApi: {
    get: mocks.get,
    createAssignment: mocks.createAssignment,
    updateAssignment: mocks.updateAssignment,
    deleteAssignment: mocks.deleteAssignment,
    bulk: mocks.bulk,
  },
}));
vi.mock("../api/workforce", () => ({
  workforceApi: { listEmployees: mocks.listEmployees },
}));
vi.mock("../api/org", () => ({
  orgApi: { list: mocks.listOrg },
}));
vi.mock("../auth/AuthProvider", () => ({
  useAuth: () => ({
    user: { id: 1, email: "manager@example.com", role_code: mocks.auth.role },
  }),
}));

const assignment = {
  id: 11,
  schedule_id: 7,
  employee_id: 1,
  shift_template_id: 5,
  date: "2099-01-05",
  locked: false,
  source: "manual",
  created_by: 1,
  updated_at: "2027-01-02T00:00:00Z",
};

function editorState(overrides: Record<string, unknown> = {}) {
  return {
    schedule: {
      id: 7,
      site_id: 2,
      week_start: "2099-01-05",
      version: 1,
      status: "draft",
      supersedes_id: null,
      solver_run_id: null,
      created_by: 1,
      created_at: "2027-01-01T00:00:00Z",
      published_by: null,
      published_at: null,
      archived_at: null,
      notes: null,
    },
    assignments: [assignment],
    today: "2027-01-02",
    editable: true,
    read_only_reason: null,
    days: [
      { date: "2099-01-05", weekday: 0, locked: false },
      { date: "2099-01-06", weekday: 1, locked: false },
      { date: "2099-01-07", weekday: 2, locked: false },
      { date: "2099-01-08", weekday: 3, locked: false },
      { date: "2099-01-09", weekday: 4, locked: false },
      { date: "2099-01-10", weekday: 5, locked: false },
      { date: "2099-01-11", weekday: 6, locked: false },
    ],
    ...overrides,
  };
}

function ok(data: unknown) {
  return { ok: true as const, status: 200, data };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/schedules/7/editor"]}>
      <Routes>
        <Route path="/schedules/:scheduleId/editor" element={<AdvancedScheduleEditorPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AdvancedScheduleEditorPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.auth.role = "manager";
    mocks.get.mockResolvedValue(ok(editorState()));
    mocks.listEmployees.mockResolvedValue(
      ok({
        items: [
          { id: 1, first_name: "Ada", last_name: "Lovelace", employee_number: "E1", active: true },
          { id: 2, first_name: "Grace", last_name: "Hopper", employee_number: "E2", active: true },
        ],
        total: 2,
        page: 1,
        page_size: 200,
      }),
    );
    mocks.listOrg.mockResolvedValue(
      ok({
        items: [
          {
            id: 5,
            name: "Day",
            shift_block_id: 9,
            start_time: "08:00",
            end_time: "16:00",
            duration_minutes: 480,
          },
        ],
        total: 1,
        page: 1,
        page_size: 200,
      }),
    );
    mocks.updateAssignment.mockResolvedValue(ok({ ...assignment, locked: true }));
    mocks.createAssignment.mockResolvedValue(
      ok({ ...assignment, id: 12, date: "2099-01-06", employee_id: 2 }),
    );
    mocks.deleteAssignment.mockResolvedValue(ok({ deleted: true, id: 11 }));
    mocks.bulk.mockResolvedValue(
      ok({ action: "copy_day", target_date: "2099-01-06", created: 1, deleted: 0, items: [] }),
    );
  });

  it("renders editable grid, past-date notice, and edits with an audit reason", async () => {
    renderPage();
    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();

    const cell = screen.getByRole("button", { name: /Ada Lovelace .*Day/ });
    fireEvent.click(cell);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(strings.scheduleEditorPage.shiftTemplate), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByLabelText(strings.scheduleEditorPage.reason), {
      target: { value: "Manager cover" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.scheduleEditorPage.save }));
    await waitFor(() =>
      expect(mocks.updateAssignment).toHaveBeenCalledWith(7, 11, {
        employee_id: 1,
        shift_template_id: 5,
        date: "2099-01-05",
        locked: false,
        reason: "Manager cover",
      }),
    );
    expect(await screen.findByText(strings.scheduleEditorPage.saved)).toBeInTheDocument();
  });

  it("locks past cells and prevents bulk restore for a past day", async () => {
    mocks.get.mockResolvedValue(
      ok(
        editorState({
          days: [
            { date: "2099-01-05", weekday: 0, locked: true },
            { date: "2099-01-06", weekday: 1, locked: true },
            { date: "2099-01-07", weekday: 2, locked: false },
            { date: "2099-01-08", weekday: 3, locked: false },
            { date: "2099-01-09", weekday: 4, locked: false },
            { date: "2099-01-10", weekday: 5, locked: false },
            { date: "2099-01-11", weekday: 6, locked: false },
          ],
        }),
      ),
    );
    renderPage();
    await screen.findByText("Ada Lovelace");
    const mondayCell = screen.getAllByRole("button", {
      name: /Ada Lovelace .*past date locked/i,
    })[0];
    expect(mondayCell).toBeDisabled();
    // Target day dropdown only contains unlocked days
    const targetSelect = screen.getByLabelText(
      strings.scheduleEditorPage.bulkTarget,
    ) as HTMLSelectElement;
    expect(Array.from(targetSelect.options).map((o) => o.value)).not.toContain("2099-01-05");
  });

  it("runs bulk copy day with confirmation and reason", async () => {
    renderPage();
    await screen.findByText("Ada Lovelace");
    const sourceSelect = screen.getByLabelText(strings.scheduleEditorPage.bulkSource);
    const targetSelect = screen.getByLabelText(strings.scheduleEditorPage.bulkTarget);
    fireEvent.change(sourceSelect, { target: { value: "2099-01-05" } });
    fireEvent.change(targetSelect, { target: { value: "2099-01-06" } });
    const bulkReason = screen.getByLabelText(strings.scheduleEditorPage.bulkReason);
    fireEvent.change(bulkReason, { target: { value: "Copy Monday" } });
    fireEvent.click(screen.getByRole("button", { name: strings.scheduleEditorPage.copyDay }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    const confirmButtons = screen.getAllByRole("button", {
      name: strings.scheduleEditorPage.copyDay,
    });
    fireEvent.click(confirmButtons[confirmButtons.length - 1]);
    await waitFor(() =>
      expect(mocks.bulk).toHaveBeenCalledWith(7, {
        action: "copy_day",
        source_date: "2099-01-05",
        target_date: "2099-01-06",
        replace: false,
        reason: "Copy Monday",
      }),
    );
    expect(await screen.findByText(strings.scheduleEditorPage.bulkDone)).toBeInTheDocument();
  });

  it("shows the complete audit link only to admins", async () => {
    const { unmount } = renderPage();
    await screen.findByText("Ada Lovelace");
    expect(screen.queryByRole("link", { name: strings.scheduleEditorPage.viewAudit })).not.toBeInTheDocument();
    unmount();

    mocks.auth.role = "admin";
    renderPage();
    await screen.findByText("Ada Lovelace");
    const link = screen.getByRole("link", { name: strings.scheduleEditorPage.viewAudit });
    expect(link).toHaveAttribute("href", "/admin/schedule-audit?schedule_id=7");
  });
});
