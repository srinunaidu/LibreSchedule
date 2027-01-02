// SPDX-License-Identifier: Apache-2.0
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ScheduleWeekViewPage } from "./ScheduleWeekViewPage";

const site = { id: 10, name: "Main Hospital" };
const team = { id: 2, name: "Ward A", site_id: 10 };
const role = { id: 3, name: "Nurse", code: "NUR" };
const template = {
  id: 5,
  name: "AM",
  code: "AM",
  shift_block_id: 9,
  start_time: "06:00:00",
  end_time: "14:00:00",
  duration_minutes: 480,
};
const employees = {
  items: [
    { id: 1, first_name: "Ada", last_name: "Lovelace", team_id: 2, role_id: 3, active: true },
    { id: 2, first_name: "Bob", last_name: "Jones", team_id: 2, role_id: 3, active: true },
  ],
  total: 2,
  page: 1,
  page_size: 500,
};
const schedule = {
  id: 77,
  site_id: 10,
  week_start: "2026-01-05",
  version: 1,
  status: "published" as const,
  supersedes_id: null,
  solver_run_id: null,
  created_by: 1,
  created_at: "2026-01-01T00:00:00Z",
  published_by: 1,
  published_at: "2026-01-02T00:00:00Z",
  archived_at: null,
  notes: null,
};
const assignments = [
  {
    id: 100,
    schedule_id: 77,
    employee_id: 1,
    shift_template_id: 5,
    date: "2026-01-05",
    locked: false,
    source: "manual",
    created_by: 1,
    updated_at: "2026-01-01T00:00:00Z",
  },
  {
    id: 101,
    schedule_id: 77,
    employee_id: null,
    shift_template_id: 5,
    date: "2026-01-06",
    locked: false,
    source: "manual",
    created_by: 1,
    updated_at: "2026-01-01T00:00:00Z",
  },
];

function ok(data: unknown) {
  return { ok: true as const, data, response: new Response() };
}
function err(detail: string) {
  return { ok: false as const, error: { detail, code: "bad" }, response: new Response() };
}

const api = vi.hoisted(() => ({
  list: vi.fn(),
  listAssignments: vi.fn(),
  listSolverRuns: vi.fn(),
}));
const org = vi.hoisted(() => ({ list: vi.fn() }));
const wf = vi.hoisted(() => ({ listEmployees: vi.fn() }));
const demand = vi.hoisted(() => ({ list: vi.fn() }));
const auth = vi.hoisted(() => ({
  useAuth: vi.fn(() => ({ user: { id: 42, email: "admin@example.com", role_code: "admin" } })),
}));

vi.mock("../api/schedules", () => ({ schedulesApi: api }));
vi.mock("../api/org", () => ({ orgApi: org }));
vi.mock("../api/workforce", () => ({ workforceApi: wf }));
vi.mock("../api/demand", () => ({ demandApi: demand }));
vi.mock("../auth/AuthProvider", () => ({ useAuth: auth.useAuth }));

function renderView(initial = "/schedules/view?site_id=10&week_start=2026-01-05&status=published") {
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <Routes>
        <Route path="/schedules/view" element={<ScheduleWeekViewPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ScheduleWeekViewPage (WSV-1)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    org.list.mockImplementation(async (resource: string) => {
      if (resource === "sites") return ok({ items: [site], total: 1, page: 1, page_size: 200 });
      if (resource === "teams") return ok({ items: [team], total: 1, page: 1, page_size: 500 });
      if (resource === "job-roles") return ok({ items: [role], total: 1, page: 1, page_size: 500 });
      if (resource === "shift-templates") return ok({ items: [template], total: 1, page: 1, page_size: 500 });
      return ok({ items: [], total: 0, page: 1, page_size: 200 });
    });
    wf.listEmployees.mockResolvedValue(ok(employees));
    api.list.mockResolvedValue(ok({ items: [schedule], total: 1, limit: 100, offset: 0 }));
    api.listAssignments.mockResolvedValue(ok({ items: assignments }));
  });

  afterEach(() => cleanup());

  it("renders read-only weekly grid with day headers and shift cells", async () => {
    renderView();
    expect(await screen.findByText("Schedule view")).toBeInTheDocument();
    // week label
    expect(await screen.findByText(/Week of 2026-01-05/)).toBeInTheDocument();
    // table headers: Employee + 7 days
    const table = await screen.findByRole("table");
    const headers = within(table).getAllByRole("columnheader");
    expect(headers.length).toBe(8);
    expect(headers[0]).toHaveTextContent("Employee");
    // employee row
    expect(screen.getByText("Ada Lovelace")).toBeInTheDocument();
    expect(screen.getByText("#1")).toBeInTheDocument();
    // role badge
    expect(screen.getAllByText("Nurse").length).toBeGreaterThan(0);
    // shift label and time range
    expect(screen.getAllByText("AM").length).toBeGreaterThan(0);
    expect(screen.getAllByText("06:00–14:00").length).toBeGreaterThan(0);
    // open shifts row distinct
    expect(screen.getByText("Open shifts")).toBeInTheDocument();
    expect(screen.getAllByText("Open shift (unassigned)").length).toBeGreaterThan(0);
    // no mutating controls
    expect(screen.queryByRole("button", { name: /publish/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add assignment/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remove/i })).not.toBeInTheDocument();
  });

  it("week navigation updates week_start", async () => {
    renderView();
    await screen.findByText("Ada Lovelace");
    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    await waitFor(() => {
      expect(api.list).toHaveBeenCalledWith(expect.objectContaining({ week_start: "2026-01-12" }));
    });
  });

  it("shows explicit empty state when no schedule exists", async () => {
    api.list.mockResolvedValue(ok({ items: [], total: 0, limit: 100, offset: 0 }));
    renderView();
    expect(await screen.findByText("No schedule for this week")).toBeInTheDocument();
    expect(screen.getByText(/No schedule exists/)).toBeInTheDocument();
  });

  it("shows error detail when schedule load fails", async () => {
    api.list.mockResolvedValue(err("Boom"));
    renderView();
    expect(await screen.findByRole("alert")).toHaveTextContent("Boom");
  });

  it("defaults status to published and week_start to current Monday when missing", async () => {
    // Render with no query params
    const now = new Date();
    const x = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
    const day = x.getUTCDay() || 7;
    if (day !== 1) x.setUTCDate(x.getUTCDate() - (day - 1));
    const monday = x.toISOString().slice(0, 10);

    render(
      <MemoryRouter initialEntries={["/schedules/view?site_id=10"]}>
        <Routes>
          <Route path="/schedules/view" element={<ScheduleWeekViewPage />} />
        </Routes>
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(api.list).toHaveBeenCalledWith(expect.objectContaining({ status: "published", week_start: monday }));
    });
  });
});

describe("ScheduleWeekViewPage (WSV-2 filters)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    org.list.mockImplementation(async (resource: string) => {
      if (resource === "sites") return ok({ items: [site], total: 1, page: 1, page_size: 200 });
      if (resource === "teams") return ok({ items: [team], total: 1, page: 1, page_size: 500 });
      if (resource === "job-roles") return ok({ items: [role], total: 1, page: 1, page_size: 500 });
      if (resource === "shift-templates") return ok({ items: [template], total: 1, page: 1, page_size: 500 });
      return ok({ items: [], total: 0, page: 1, page_size: 200 });
    });
    wf.listEmployees.mockResolvedValue(ok(employees));
    api.list.mockResolvedValue(ok({ items: [schedule], total: 1, limit: 100, offset: 0 }));
    api.listAssignments.mockResolvedValue(ok({ items: assignments }));
  });

  afterEach(() => cleanup());

  it("filters by assignment status (open/assigned) and composes with employee filter; clear resets", async () => {
    renderView();
    await screen.findByText("Ada Lovelace");

    // Open only: hides assigned cells, keeps open row
    fireEvent.change(screen.getByLabelText("Assignment status"), { target: { value: "open" } });
    await waitFor(() => {
      expect(screen.getByText("Open shifts")).toBeInTheDocument();
    });
    // Ada's assigned AM on 2026-01-05 should not be shown (no assigned assignments rendered)
    // but row may remain; open row shows.
    expect(screen.queryByText("Bob Jones")).toBeInTheDocument(); // rows still visible
    // status reflected as chip
    expect(screen.getByRole("button", { name: /Remove filter: Assignment status: Open/i })).toBeInTheDocument();

    // Compose with employee filter (AND) -> employee=Bob means open row hidden and Bob row visible
    fireEvent.change(screen.getByLabelText("Employee", { selector: "#sv-filter-employee" }), { target: { value: "2" } });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Remove filter: Employee: Bob Jones/i })).toBeInTheDocument();
    });
    // open assignments are not Bob's, so open row should be gone
    expect(screen.queryByText("Open shifts")).not.toBeInTheDocument();

    // Clear filters resets to defaults (site/week preserved) and removes chips
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Remove filter:/i })).not.toBeInTheDocument();
    });
    expect(screen.getByText("Ada Lovelace")).toBeInTheDocument();
    expect(screen.getByText("Open shifts")).toBeInTheDocument();
  });

  it("search filters rows by employee name (debounced) and clearing restores", async () => {
    renderView();
    await screen.findByText("Ada Lovelace");

    const search = screen.getByLabelText("Search");
    fireEvent.change(search, { target: { value: "Bob" } });
    expect((search as HTMLInputElement).value).toBe("Bob");

    // debounce (300ms) then URL updates and grid filters
    await waitFor(() => {
      expect(screen.queryByText("Ada Lovelace")).not.toBeInTheDocument();
    }, { timeout: 2000 });
    expect(screen.getByText("Bob Jones")).toBeInTheDocument();

    // clear via chip
    const chip = screen.getByRole("button", { name: /Remove filter: Search: Bob/i });
    fireEvent.click(chip);
    await waitFor(() => {
      expect(screen.getByText("Ada Lovelace")).toBeInTheDocument();
    });
  });
});

describe("ScheduleWeekViewPage (WSV-3 coverage overlay)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    org.list.mockImplementation(async (resource: string) => {
      if (resource === "sites") return ok({ items: [site], total: 1, page: 1, page_size: 200 });
      if (resource === "teams") return ok({ items: [team], total: 1, page: 1, page_size: 500 });
      if (resource === "job-roles") return ok({ items: [role], total: 1, page: 1, page_size: 500 });
      if (resource === "shift-templates") return ok({ items: [template], total: 1, page: 1, page_size: 500 });
      if (resource === "shift-blocks") return ok({ items: [{ id: 9, name: "AM Block" }], total: 1, page: 1, page_size: 200 });
      return ok({ items: [], total: 0, page: 1, page_size: 200 });
    });
    wf.listEmployees.mockResolvedValue(ok(employees));
    api.list.mockResolvedValue(ok({ items: [schedule], total: 1, limit: 100, offset: 0 }));
    api.listAssignments.mockResolvedValue(ok({ items: assignments }));
    api.listSolverRuns.mockResolvedValue(ok({ items: [] }));
    demand.list.mockResolvedValue(ok({
      items: [
        { id: 1, team_id: 2, job_role_id: 3, shift_block_id: 9, date: "2026-01-05", required_headcount: 2, source: "manual", updated_by: 1, updated_at: "2026-01-01T00:00:00Z" },
        { id: 2, team_id: 2, job_role_id: 3, shift_block_id: 9, date: "2026-01-06", required_headcount: 1, source: "manual", updated_by: 1, updated_at: "2026-01-01T00:00:00Z" },
      ],
      total: 2, page: 1, page_size: 500,
    }));
  });

  afterEach(() => cleanup());

  it("toggle defaults off and does not fetch coverage data", async () => {
    renderView();
    await screen.findByText("Ada Lovelace");
    const toggle = screen.getByLabelText("Show coverage") as HTMLInputElement;
    expect(toggle.checked).toBe(false);
    expect(screen.queryByText("Coverage overlay")).not.toBeInTheDocument();
    expect(api.listSolverRuns).not.toHaveBeenCalled();
    expect(demand.list).not.toHaveBeenCalled();
  });

  it("shows coverage overlay with demand source and shortfall/no-target states", async () => {
    renderView("/schedules/view?site_id=10&week_start=2026-01-05&status=published&show_coverage=1");
    await screen.findByText("Ada Lovelace");
    expect(await screen.findByText("Coverage overlay")).toBeInTheDocument();
    expect(await screen.findByText("Demand grid")).toBeInTheDocument();
    // 2026-01-05 has 1 assigned, required 2 => shortfall 1
    expect(await screen.findByText("1 short")).toBeInTheDocument();
    // 2026-01-06 has 1 open assignment assigned to block 9? assignment 101 is employee null, template 5 block 9 => assigned count 1, required 1 => OK
    expect(screen.getAllByText("OK").length).toBeGreaterThan(0);
    // other days have no demand target but block exists; they show No target
    expect(screen.getAllByText("No target").length).toBeGreaterThan(0);
  });

  it("uses solver snapshot source when present for the schedule", async () => {
    api.listSolverRuns.mockResolvedValue(ok({
      items: [
        { id: 99, schedule_id: 77, site_id: 10, week_start: "2026-01-05", status: "completed", stats: { demand_snapshot: [
          { date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 5 },
        ] } },
      ],
    }));
    renderView("/schedules/view?site_id=10&week_start=2026-01-05&status=published&show_coverage=1");
    await screen.findByText("Ada Lovelace");
    expect(await screen.findByText("Solver (latest run)")).toBeInTheDocument();
    expect(await screen.findByText("4 short")).toBeInTheDocument(); // 5 required, 1 assigned on 2026-01-05
  });
});

describe("ScheduleWeekViewPage (WSV-6 presets)", () => {
  const memoryStore = new Map<string, string>();
  const localStorageMock = {
    getItem: (k: string) => (memoryStore.has(k) ? memoryStore.get(k)! : null),
    setItem: (k: string, v: string) => { memoryStore.set(k, String(v)); },
    removeItem: (k: string) => { memoryStore.delete(k); },
    clear: () => { memoryStore.clear(); },
  };

  beforeEach(() => {
    vi.clearAllMocks();
    memoryStore.clear();
    Object.defineProperty(window, "localStorage", { value: localStorageMock, configurable: true, writable: true });
    org.list.mockImplementation(async (resource: string) => {
      if (resource === "sites") return ok({ items: [site], total: 1, page: 1, page_size: 200 });
      if (resource === "teams") return ok({ items: [team], total: 1, page: 1, page_size: 500 });
      if (resource === "job-roles") return ok({ items: [role], total: 1, page: 1, page_size: 500 });
      if (resource === "shift-templates") return ok({ items: [template], total: 1, page: 1, page_size: 500 });
      return ok({ items: [], total: 0, page: 1, page_size: 200 });
    });
    wf.listEmployees.mockResolvedValue(ok(employees));
    api.list.mockResolvedValue(ok({ items: [schedule], total: 1, limit: 100, offset: 0 }));
    api.listAssignments.mockResolvedValue(ok({ items: assignments }));
  });

  afterEach(() => cleanup());

  it("saves a named preset for the current user", async () => {
    renderView("/schedules/view?site_id=10&week_start=2026-01-05&status=published&team_id=2&assignment_status=open&show_coverage=1");
    await screen.findByText("Ada Lovelace");

    const nameInput = screen.getByLabelText("Preset name");
    fireEvent.change(nameInput, { target: { value: "Open nights" } });
    fireEvent.click(screen.getByRole("button", { name: "Save current view" }));

    expect(await screen.findByText("View saved.")).toBeInTheDocument();
    const raw = window.localStorage.getItem("libreschedule:wsv-presets:v1:42");
    expect(raw).toBeTruthy();
    const parsed = JSON.parse(raw as string);
    expect(parsed).toHaveLength(1);
    expect(parsed[0].name).toBe("Open nights");
    expect(parsed[0].payload.site_id).toBe("10");
    expect(parsed[0].payload.team_id).toBe("2");
    expect(parsed[0].payload.filters.assignmentStatus).toBe("open");
    expect(parsed[0].payload.show_coverage).toBe(true);
    expect(parsed[0].payload.week_mode).toBe("current");
  });

  it("applies a saved preset and updates URL/query state without pinning past week", async () => {
    window.localStorage.setItem(
      "libreschedule:wsv-presets:v1:42",
      JSON.stringify([
        {
          id: "p1",
          name: "Open only",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          payload: {
            version: 1,
            site_id: "10",
            team_id: "2",
            status: "published",
            filters: { employeeId: null, roleId: null, shiftTemplateId: null, assignmentStatus: "open", query: "" },
            show_coverage: false,
            week_mode: "current",
          },
        },
      ]),
    );

    // start on a different/past week with no filters
    renderView("/schedules/view?site_id=10&week_start=2025-12-01&status=published");
    await screen.findByText("Ada Lovelace");

    const select = screen.getByLabelText("Saved view");
    fireEvent.change(select, { target: { value: "p1" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(await screen.findByText("View preset applied.")).toBeInTheDocument();
    // applied preset sets assignment_status=open (chip appears) and restores team/site
    expect(await screen.findByRole("button", { name: /Remove filter: Assignment status: Open/i })).toBeInTheDocument();
    // week should default to current week (todayMonday) not the old 2025-12-01
    expect(screen.queryByText("Week of 2025-12-01")).not.toBeInTheDocument();
  });

  it("deletes own preset", async () => {
    window.localStorage.setItem(
      "libreschedule:wsv-presets:v1:42",
      JSON.stringify([
        {
          id: "p1",
          name: "To delete",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          payload: {
            version: 1,
            site_id: "10",
            team_id: null,
            status: "published",
            filters: { employeeId: null, roleId: null, shiftTemplateId: null, assignmentStatus: "all", query: "" },
            show_coverage: false,
            week_mode: "current",
          },
        },
      ]),
    );

    renderView();
    await screen.findByText("Ada Lovelace");

    const select = screen.getByLabelText("Saved view");
    fireEvent.change(select, { target: { value: "p1" } });
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    expect(await screen.findByText("View preset deleted.")).toBeInTheDocument();
    const raw = window.localStorage.getItem("libreschedule:wsv-presets:v1:42");
    expect(JSON.parse(raw as string)).toEqual([]);
  });

  it("handles corrupt localStorage gracefully and requires name to save", async () => {
    window.localStorage.setItem("libreschedule:wsv-presets:v1:42", "{not-json");
    renderView();
    await screen.findByText("Ada Lovelace");

    // corrupt storage does not crash; presets list is empty
    const select = screen.getByLabelText("Saved view") as HTMLSelectElement;
    expect(select.options.length).toBe(1); // only placeholder

    fireEvent.click(screen.getByRole("button", { name: "Save current view" }));
    expect(await screen.findByText("Enter a preset name.")).toBeInTheDocument();
  });
});
