// SPDX-License-Identifier: Apache-2.0
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ScheduleDetailPage } from "./ScheduleDetailPage";

const schedule = {
  id: 1,
  site_id: 10,
  week_start: "2099-01-05",
  version: 1,
  status: "draft" as const,
  supersedes_id: null,
  solver_run_id: null,
  created_by: 1,
  created_at: "2099-01-01T00:00:00Z",
  published_by: null,
  published_at: null,
  archived_at: null,
  notes: null,
};

const assignments = [
  {
    id: 100,
    schedule_id: 1,
    employee_id: 1,
    shift_template_id: 5,
    date: "2099-01-05",
    locked: false,
    source: "manual",
    created_by: 1,
    updated_at: "2099-01-01T00:00:00Z",
  },
];

const employees = { items: [{ id: 1, first_name: "Ada", last_name: "Lovelace", team_id: 2, role_id: 3, active: true }], total: 1, page: 1, page_size: 200 };
const templates = { items: [{ id: 5, name: "AM", shift_block_id: 9, start_time: "06:00", end_time: "14:00", duration_minutes: 480 }], total: 1, page: 1, page_size: 200 };
const teams = { items: [{ id: 2, name: "Team A" }], total: 1, page: 1, page_size: 200 };
const blocks = { items: [{ id: 9, name: "Morning" }], total: 1, page: 1, page_size: 200 };

function ok(data: unknown) {
  return { ok: true as const, data, response: new Response() };
}
function err(detail: string, code = "bad_request") {
  return { ok: false as const, error: { detail, code }, response: new Response() };
}

const api = vi.hoisted(() => ({
  get: vi.fn(),
  listAssignments: vi.fn(),
  addAssignment: vi.fn(),
  updateAssignment: vi.fn(),
  removeAssignment: vi.fn(),
  publish: vi.fn(),
  newVersion: vi.fn(),
  submitApproval: vi.fn(),
  approve: vi.fn(),
  rejectApproval: vi.fn(),
  bulkPublish: vi.fn(),
  list: vi.fn(),
  listSolverRuns: vi.fn(),
  listTimeOffRequests: vi.fn(),
}));

vi.mock("../api/schedules", () => ({ schedulesApi: api }));
vi.mock("../auth/AuthProvider", () => ({
  useAuth: () => ({ user: { id: 1, role_code: "admin", email: "admin@example.com" } }),
}));
vi.mock("../api/workforce", () => ({ workforceApi: { listEmployees: vi.fn(async () => ok(employees)) } }));
vi.mock("../api/org", () => ({ orgApi: { list: vi.fn(async (resource: string) => {
  if (resource === "shift-templates") return ok(templates);
  if (resource === "teams") return ok(teams);
  if (resource === "shift-blocks") return ok(blocks);
  return ok({ items: [], total: 0, page: 1, page_size: 200 });
}) } }));
vi.mock("../api/demand", () => ({ demandApi: { list: vi.fn(async () => ok({ items: [{ id: 1, date: "2099-01-05", team_id: 2, job_role_id: 3, shift_block_id: 9, required_headcount: 2, source: "manual" }], total: 1, page: 1, page_size: 500 })) } }));
vi.mock("../api/settings", () => ({ settingsApi: { list: vi.fn(async () => ok({ items: [{ key: "schedule.constraints", value: { max_hours_per_week: 40, max_consecutive_days: 5 }, is_default: false, updated_by: 1, updated_at: null }] })) } }));

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/schedules/1"]}>
      <Routes>
        <Route path="/schedules/:scheduleId" element={<ScheduleDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ScheduleDetailPage (B19)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockResolvedValue(ok(schedule));
    api.listAssignments.mockResolvedValue(ok({ items: assignments }));
    api.addAssignment.mockResolvedValue(ok({ ...assignments[0], id: 101, date: "2099-01-06" }));
    api.updateAssignment.mockResolvedValue(ok({ ...assignments[0], locked: true }));
    api.removeAssignment.mockResolvedValue(ok({ deleted: true, id: 100 }));
    api.publish.mockResolvedValue(ok({ ...schedule, status: "published" }));
    api.newVersion.mockResolvedValue(ok({ ...schedule, id: 2, version: 2 }));
    api.submitApproval.mockResolvedValue(ok({ ...schedule, status: "pending_approval" }));
    api.approve.mockResolvedValue(ok({ ...schedule, status: "published" }));
    api.rejectApproval.mockResolvedValue(ok({ ...schedule, status: "draft", approval_note: "Fix" }));
    api.bulkPublish.mockResolvedValue(ok({ published: [], failed: [] }));
    api.list.mockResolvedValue(ok({ items: [schedule], total: 1, limit: 100, offset: 0 }));
    api.listSolverRuns.mockResolvedValue(ok({ items: [] }));
    api.listTimeOffRequests.mockResolvedValue(ok({ items: [] }));
  });

  afterEach(() => cleanup());

  it("renders grid with employee row and day columns", async () => {
    renderPage();
    expect(await screen.findByText("Week grid")).toBeInTheDocument();
    expect(screen.getByText("Ada Lovelace")).toBeInTheDocument();
    // day headers in grid
    const grid = screen.getByRole("grid", { name: "Week grid" });
    expect(within(grid).getAllByRole("columnheader").length).toBe(8); // employee + 7 days
    // existing assignment shown
    expect(screen.getByRole("button", { name: /Ada Lovelace .*AM/i })).toBeInTheDocument();
  });

  it("edit triggers save (update assignment)", async () => {
    renderPage();
    const cell = await screen.findByRole("button", { name: /Ada Lovelace .*AM/i });
    fireEvent.click(cell);
    expect(await screen.findByRole("dialog", { name: /Edit cell/i })).toBeInTheDocument();
    const select = screen.getByLabelText("Shift template");
    fireEvent.change(select, { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.updateAssignment).toHaveBeenCalled());
    expect(api.updateAssignment).toHaveBeenCalledWith(1, 100, expect.objectContaining({ shift_template_id: 5 }));
  });

  it("undo/redo calls API to revert and reapply", async () => {
    renderPage();
    const cell = await screen.findByRole("button", { name: /Ada Lovelace .*AM/i });
    fireEvent.click(cell);
    await screen.findByRole("dialog", { name: /Edit cell/i });
    fireEvent.change(screen.getByLabelText("Shift template"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.updateAssignment).toHaveBeenCalledTimes(1));

    // undo (Ctrl+Z)
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await waitFor(() => expect(api.updateAssignment).toHaveBeenCalledTimes(2));

    // redo (Ctrl+Y)
    fireEvent.keyDown(window, { key: "y", ctrlKey: true });
    await waitFor(() => expect(api.updateAssignment).toHaveBeenCalledTimes(3));
  });

  it("shows publish dialog with checklist and compare", async () => {
    renderPage();
    const publishBtn = await screen.findByRole("button", { name: "Publish" });
    fireEvent.click(publishBtn);
    const dialog = await screen.findByRole("dialog", { name: "Publish schedule" });
    expect(within(dialog).getByText("Pre-publish checklist")).toBeInTheDocument();
    expect(within(dialog).getByText(/Publishing notifies affected associates/i)).toBeInTheDocument();
    // confirm publish
    const confirm = within(dialog).getByRole("button", { name: "Confirm publish" });
    fireEvent.click(confirm);
    await waitFor(() => expect(api.publish).toHaveBeenCalledWith(1));
  });

  it("shows empty state when no employees", async () => {
    const { workforceApi } = await import("../api/workforce");
    (workforceApi.listEmployees as unknown as { mockResolvedValueOnce: (v: unknown) => void }).mockResolvedValueOnce(ok({ items: [], total: 0, page: 1, page_size: 200 }));
    renderPage();
    expect(await screen.findByText("No associates found for this site/team filter.")).toBeInTheDocument();
  });

  it("shows error when schedule load fails", async () => {
    api.get.mockResolvedValueOnce(err("boom"));
    renderPage();
    expect(await screen.findByText("boom")).toBeInTheDocument();
  });

  it("shows autosave conflict reload prompt on 409", async () => {
    api.updateAssignment.mockResolvedValueOnce({ ok: false, error: { detail: "conflict", code: "schedule_version_conflict" }, response: new Response() });
    renderPage();
    const cell = await screen.findByRole("button", { name: /Ada Lovelace .*AM/i });
    fireEvent.click(cell);
    await screen.findByRole("dialog", { name: /Edit cell/i });
    fireEvent.change(screen.getByLabelText("Shift template"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Reload to continue/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
  });

  it("shows submit-for-approval to managers (not publish) and submits note", async () => {
    const auth = await import("../auth/AuthProvider");
    const spy = vi.spyOn(auth, "useAuth").mockReturnValue({
      user: { ...makeAdminUser(), role_code: "manager" },
      status: "authenticated",
      sessionExpired: false,
      clearSessionExpired: () => undefined,
      signIn: async () => ({ ok: true, user: makeAdminUser() }),
      signOut: async () => undefined,
    } as never);
    renderPage();
    expect(await screen.findByRole("button", { name: "Submit for approval" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Submit for approval" }));
    const dialog = await screen.findByRole("dialog", { name: "Submit schedule for approval" });
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Please review" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Submit" }));
    await waitFor(() =>
      expect(api.submitApproval).toHaveBeenCalledWith(1, "Please review"),
    );
    spy.mockRestore();
  });

  it("lets admins approve or reject pending schedules", async () => {
    api.get.mockResolvedValue(ok({ ...schedule, status: "pending_approval", approval_note: "Ready" }));
    renderPage();
    expect(await screen.findByText(/awaiting Admin approval/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve & publish" }));
    const dialog = await screen.findByRole("dialog", { name: "Approve and publish schedule" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve & publish" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith(1, null));
  });

  it("disables past-date cells in draft schedules", async () => {
    api.get.mockResolvedValue(ok({ ...schedule, week_start: "2020-01-06" }));
    api.listAssignments.mockResolvedValue(ok({ items: [] }));
    renderPage();
    expect(await screen.findByText(/Past dates are locked/i)).toBeInTheDocument();
    const cells = screen.getAllByRole("button", { name: /Ada Lovelace .*past date locked/i });
    expect(cells[0]).toBeDisabled();
  });
});

function makeAdminUser() {
  return {
    id: 1,
    email: "admin@example.com",
    display_name: "Admin",
    role_code: "admin",
    active: true,
    must_change_password: false,
    external_subject: null,
    last_login_at: null,
    created_at: "2099-01-01T00:00:00Z",
    updated_at: "2099-01-01T00:00:00Z",
  };
}
