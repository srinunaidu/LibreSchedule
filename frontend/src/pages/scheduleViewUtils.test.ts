// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import type { ScheduleAssignment } from "../api/schedules";
import type { EmployeeRef, ShiftTemplateRef } from "./scheduleEditorUtils";
import {
  DEFAULT_SCHEDULE_VIEW_FILTERS,
  buildCoverageRows,
  buildScheduleViewCsv,
  conflictsToParam,
  coverageToParam,
  csvEscape,
  deriveScheduleConflicts,
  extractSolverDemandSnapshot,
  filterScheduleView,
  filtersFromSearchParams,
  filtersToSearchParams,
  hasActiveFilters,
  isUnavailableOnDate,
  isoWeekday,
  parseConflictsToggle,
  parseCoverageToggle,
  scheduleViewCsvFilename,
  timeOffOverlapsDate,
} from "./scheduleViewUtils";
import { computeCoverage } from "./scheduleEditorUtils";

const employees: EmployeeRef[] = [
  { id: 1, first_name: "Ada", last_name: "Lovelace", role_id: 10, team_id: 2 },
  { id: 2, first_name: "Bob", last_name: "Jones", role_id: 11, team_id: 2 },
  { id: 3, first_name: "Cara", last_name: "Ng", role_id: 10, team_id: 2 },
];

const templates = new Map<number, ShiftTemplateRef>([
  [5, { id: 5, name: "AM", code: "AM" }],
  [6, { id: 6, name: "Night", code: "N" }],
]);

function a(partial: Partial<ScheduleAssignment> & Pick<ScheduleAssignment, "id" | "date" | "shift_template_id">): ScheduleAssignment {
  return {
    id: partial.id,
    schedule_id: 77,
    employee_id: partial.employee_id ?? null,
    shift_template_id: partial.shift_template_id,
    date: partial.date,
    locked: false,
    source: "manual",
    created_by: 1,
    updated_at: "2026-01-01T00:00:00Z",
  };
}

const assignments: ScheduleAssignment[] = [
  a({ id: 100, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
  a({ id: 101, employee_id: 2, shift_template_id: 6, date: "2026-01-05" }),
  a({ id: 102, employee_id: null, shift_template_id: 5, date: "2026-01-06" }), // open
  a({ id: 103, employee_id: 3, shift_template_id: 6, date: "2026-01-06" }),
];

describe("scheduleViewUtils (WSV-2)", () => {
  it("defaults show all assignments and employees", () => {
    const res = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: DEFAULT_SCHEDULE_VIEW_FILTERS,
    });
    expect(res.assignments).toHaveLength(4);
    expect(res.visibleEmployees.map((e) => e.id)).toEqual([1, 2, 3]);
    expect(res.visibleOpenAssignments).toHaveLength(1);
  });

  it("filters open-only and assigned-only (AC-WSV-2.2)", () => {
    const open = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, assignmentStatus: "open" },
    });
    expect(open.assignments.every((x) => x.employee_id === null)).toBe(true);
    expect(open.visibleOpenAssignments).toHaveLength(1);
    // employee rows still visible (rows are not assignments) but have no assigned cells
    expect(open.visibleEmployees.map((e) => e.id)).toEqual([1, 2, 3]);

    const assigned = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, assignmentStatus: "assigned" },
    });
    expect(assigned.assignments.every((x) => x.employee_id !== null)).toBe(true);
    expect(assigned.visibleOpenAssignments).toHaveLength(0);
  });

  it("composes employee + role + shift template + status filters (AND)", () => {
    const res = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: {
        employeeId: 1,
        roleId: 10,
        shiftTemplateId: 5,
        assignmentStatus: "assigned",
        query: "",
      },
    });
    expect(res.visibleEmployees.map((e) => e.id)).toEqual([1]);
    expect(res.assignments.map((a) => a.id)).toEqual([100]);
    expect(res.visibleOpenAssignments).toHaveLength(0);
  });

  it("role filter limits visible rows and their assignments", () => {
    const res = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, roleId: 11 },
    });
    expect(res.visibleEmployees.map((e) => e.id)).toEqual([2]);
    expect(res.assignments.filter((a) => a.employee_id !== null).map((a) => a.id)).toEqual([101]);
  });

  it("search matches employee name/id case-insensitively", () => {
    const byName = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, query: "ada" },
    });
    expect(byName.visibleEmployees.map((e) => e.id)).toEqual([1]);
    expect(byName.assignments.filter((a) => a.employee_id !== null).map((a) => a.id)).toEqual([100]);

    const byId = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, query: "2" },
    });
    // matches Bob (id 2) and also any id containing '2'? assignment 102 has id 102 but open; employee id 2 matches
    expect(byId.visibleEmployees.some((e) => e.id === 2)).toBe(true);
  });

  it("search matches shift label and keeps matching rows", () => {
    const res = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, query: "night" },
    });
    // Bob has Night, Cara has Night
    expect(res.visibleEmployees.map((e) => e.id)).toEqual([2, 3]);
    expect(res.assignments.filter((a) => a.employee_id !== null).every((a) => a.shift_template_id === 6)).toBe(true);
  });

  it("search no-match returns empty result", () => {
    const res = filterScheduleView({
      assignments,
      employees,
      templatesById: templates,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, query: "zzzz-nope" },
    });
    expect(res.visibleEmployees).toHaveLength(0);
    expect(res.assignments).toHaveLength(0);
    expect(res.visibleOpenAssignments).toHaveLength(0);
  });

  it("URL param round-trip preserves filters and clear resets filters", () => {
    const params = new URLSearchParams("site_id=10&week_start=2026-01-05&status=published&team_id=2");
    const filters = {
      employeeId: 1,
      roleId: 10,
      shiftTemplateId: 5,
      assignmentStatus: "open" as const,
      query: "ada",
    };
    const next = filtersToSearchParams(params, filters);
    expect(next.get("site_id")).toBe("10");
    expect(next.get("week_start")).toBe("2026-01-05");
    expect(next.get("team_id")).toBe("2");
    expect(next.get("employee_id")).toBe("1");
    expect(next.get("role_id")).toBe("10");
    expect(next.get("shift_template_id")).toBe("5");
    expect(next.get("assignment_status")).toBe("open");
    expect(next.get("q")).toBe("ada");

    const parsed = filtersFromSearchParams(next);
    expect(parsed).toEqual(filters);
    expect(hasActiveFilters(parsed)).toBe(true);

    // clear = defaults (site/week preserved handled by page; util produces no filter params)
    const cleared = filtersToSearchParams(new URLSearchParams("site_id=10&week_start=2026-01-05&status=published"), DEFAULT_SCHEDULE_VIEW_FILTERS);
    expect(cleared.get("employee_id")).toBeNull();
    expect(cleared.get("role_id")).toBeNull();
    expect(cleared.get("shift_template_id")).toBeNull();
    expect(cleared.get("assignment_status")).toBeNull();
    expect(cleared.get("q")).toBeNull();
    expect(cleared.get("site_id")).toBe("10");
    expect(cleared.get("week_start")).toBe("2026-01-05");
  });
});
describe("coverage overlay helpers (WSV-3)", () => {
  it("parses and serializes coverage toggle URL param", () => {
    expect(parseCoverageToggle(null)).toBe(false);
    expect(parseCoverageToggle("0")).toBe(false);
    expect(parseCoverageToggle("false")).toBe(false);
    expect(parseCoverageToggle("1")).toBe(true);
    expect(parseCoverageToggle("true")).toBe(true);
    expect(coverageToParam(false)).toBeNull();
    expect(coverageToParam(true)).toBe("1");

    const params = new URLSearchParams("site_id=10&week_start=2026-01-05");
    params.set("show_coverage", "1");
    expect(parseCoverageToggle(params.get("show_coverage"))).toBe(true);
    const off = new URLSearchParams(params);
    const v = coverageToParam(false);
    if (v) off.set("show_coverage", v); else off.delete("show_coverage");
    expect(off.get("show_coverage")).toBeNull();
  });

  it("selects latest solver run demand snapshot for the schedule (solver source)", () => {
    const runs = [
      { id: 5, schedule_id: 77, stats: { demand_snapshot: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 2 }] } },
      { id: 8, schedule_id: 77, stats: { demand_snapshot: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 3 }] } },
      { id: 9, schedule_id: 99, stats: { demand_snapshot: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 99 }] } },
    ];
    const snap = extractSolverDemandSnapshot(runs, 77);
    expect(snap).not.toBeNull();
    expect(snap?.[0].required_headcount).toBe(3);
  });

  it("returns null when no solver snapshot exists for schedule", () => {
    const runs = [
      { id: 1, schedule_id: 77, stats: { foo: "bar" } },
      { id: 2, schedule_id: 88, stats: { demand_snapshot: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 1 }] } },
    ];
    expect(extractSolverDemandSnapshot(runs, 77)).toBeNull();
  });

  it("computeCoverage uses solver source when snapshot present, else demand, else none", () => {
    const days = ["2026-01-05", "2026-01-06"];
    const templatesById = new Map<number, ShiftTemplateRef>([[5, { id: 5, name: "AM", shift_block_id: 9 }]]);
    const asg: ScheduleAssignment[] = [
      a({ id: 1, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
      a({ id: 2, employee_id: 2, shift_template_id: 5, date: "2026-01-05" }),
    ];

    const solver = computeCoverage({
      days,
      assignments: asg,
      templatesById,
      shiftBlockIds: [9],
      demand: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 1 }],
      solverDemand: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 4 }],
    });
    expect(solver.source).toBe("solver");
    const mon = solver.cells.find((c) => c.date === "2026-01-05" && c.shiftBlockId === 9);
    expect(mon?.required).toBe(4);
    expect(mon?.assigned).toBe(2);

    const demandOnly = computeCoverage({
      days,
      assignments: asg,
      templatesById,
      shiftBlockIds: [9],
      demand: [{ date: "2026-01-05", team_id: 2, shift_block_id: 9, required_headcount: 2 }],
      solverDemand: null,
    });
    expect(demandOnly.source).toBe("demand");
    expect(demandOnly.cells.find((c) => c.date === "2026-01-05")?.required).toBe(2);

    const none = computeCoverage({
      days,
      assignments: asg,
      templatesById,
      shiftBlockIds: [9],
      demand: [],
      solverDemand: null,
    });
    expect(none.source).toBe("none");
    expect(none.cells.find((c) => c.date === "2026-01-05")?.required).toBeNull();
    expect(none.cells.find((c) => c.date === "2026-01-05")?.assigned).toBe(2);
  });

  it("buildCoverageRows computes shortfall and no-target status", () => {
    const rows = buildCoverageRows({
      cells: [
        { key: "2026-01-05|9", date: "2026-01-05", shiftBlockId: 9, required: 3, assigned: 1, source: "demand" },
        { key: "2026-01-06|9", date: "2026-01-06", shiftBlockId: 9, required: 1, assigned: 1, source: "demand" },
        { key: "2026-01-07|9", date: "2026-01-07", shiftBlockId: 9, required: null, assigned: 2, source: "none" },
      ],
      blockNames: new Map([[9, "AM Block"]]),
    });
    expect(rows[0]).toMatchObject({ shortfall: 2, status: "shortfall", blockName: "AM Block" });
    expect(rows[1]).toMatchObject({ shortfall: 0, status: "ok" });
    expect(rows[2]).toMatchObject({ shortfall: null, status: "no_target", required: null, assigned: 2 });
  });
});

describe("conflict / availability indicators (WSV-4)", () => {
  it("parses and serializes conflicts toggle URL param", () => {
    expect(parseConflictsToggle(null)).toBe(false);
    expect(parseConflictsToggle("0")).toBe(false);
    expect(parseConflictsToggle("1")).toBe(true);
    expect(parseConflictsToggle("true")).toBe(true);
    expect(conflictsToParam(false)).toBeNull();
    expect(conflictsToParam(true)).toBe("1");
  });

  it("detects approved time-off overlap (AC-WSV-4.1)", () => {
    const asg: ScheduleAssignment[] = [
      a({ id: 1, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
      a({ id: 2, employee_id: 1, shift_template_id: 5, date: "2026-01-07" }),
      a({ id: 3, employee_id: 2, shift_template_id: 5, date: "2026-01-05" }),
    ];
    const res = deriveScheduleConflicts({
      assignments: asg,
      timeOff: [
        { employee_id: 1, start_date: "2026-01-05", end_date: "2026-01-06", status: "approved" },
        { employee_id: 2, start_date: "2026-01-05", end_date: "2026-01-05", status: "pending" }, // not approved
      ],
      availabilityRules: [],
      availabilityOverrides: [],
      templatesById: templates,
    });
    expect(timeOffOverlapsDate({ employee_id: 1, start_date: "2026-01-05", end_date: "2026-01-06", status: "approved" }, "2026-01-05")).toBe(true);
    expect(timeOffOverlapsDate({ employee_id: 1, start_date: "2026-01-05", end_date: "2026-01-06", status: "approved" }, "2026-01-07")).toBe(false);

    const day5 = res.byCell.get("1|2026-01-05") ?? [];
    expect(day5.some((i) => i.kind === "time_off" && i.label === "Approved time off")).toBe(true);
    expect(day5.find((i) => i.kind === "time_off")?.detail).toContain("2026-01-05");

    // no overlap on 2026-01-07
    expect((res.byCell.get("1|2026-01-07") ?? []).some((i) => i.kind === "time_off")).toBe(false);
    // pending time off is not flagged
    expect((res.byCell.get("2|2026-01-05") ?? []).some((i) => i.kind === "time_off")).toBe(false);
  });

  it("flags unavailable from B08 rule/override when availability data is available (AC-WSV-4.2)", () => {
    // 2026-01-05 is a Monday (weekday 1)
    expect(isoWeekday("2026-01-05")).toBe(1);

    const asg: ScheduleAssignment[] = [
      a({ id: 10, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }), // Monday
      a({ id: 11, employee_id: 2, shift_template_id: 5, date: "2026-01-05" }),
      a({ id: 12, employee_id: 3, shift_template_id: 5, date: "2026-01-06" }), // Tuesday, override makes available
    ];

    const res = deriveScheduleConflicts({
      assignments: asg,
      timeOff: [],
      availabilityRules: [
        { employee_id: 1, weekday: 1, kind: "unavailable", start_time: null, end_time: null }, // Mon unavailable
        { employee_id: 2, weekday: 1, kind: "available", start_time: null, end_time: null },
        { employee_id: 3, weekday: 2, kind: "unavailable", start_time: null, end_time: null }, // Tue unavailable by rule
      ],
      availabilityOverrides: [
        // override makes employee 3 available on that Tuesday (takes precedence)
        { employee_id: 3, date: "2026-01-06", kind: "available", start_time: null, end_time: null },
      ],
      templatesById: templates,
    });

    expect(res.availabilityStatus).toBe("ok");
    expect((res.byCell.get("1|2026-01-05") ?? []).some((i) => i.kind === "unavailable" && i.label === "Unavailable")).toBe(true);
    // employee 2 has an available rule, not unavailable
    expect((res.byCell.get("2|2026-01-05") ?? []).some((i) => i.kind === "unavailable")).toBe(false);
    // employee 3 has unavailable rule but available override takes precedence
    expect((res.byCell.get("3|2026-01-06") ?? []).some((i) => i.kind === "unavailable")).toBe(false);

    // direct helper check
    expect(isUnavailableOnDate({
      employeeId: 1,
      date: "2026-01-05",
      rules: [{ employee_id: 1, weekday: 1, kind: "unavailable", start_time: null, end_time: null }],
      overrides: [],
      shiftStart: "07:00",
      shiftEnd: "15:00",
    })).toBe(true);
  });

  it("flags double-booking within loaded schedule (AC-WSV-4.3)", () => {
    const asg: ScheduleAssignment[] = [
      a({ id: 20, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
      a({ id: 21, employee_id: 1, shift_template_id: 6, date: "2026-01-05" }), // double-booked
      a({ id: 22, employee_id: 1, shift_template_id: 5, date: "2026-01-06" }), // single
      a({ id: 23, employee_id: null, shift_template_id: 5, date: "2026-01-05" }), // open shift ignored
    ];
    const res = deriveScheduleConflicts({
      assignments: asg,
      timeOff: [],
      availabilityRules: [],
      availabilityOverrides: [],
      templatesById: templates,
    });
    const day5 = res.byCell.get("1|2026-01-05") ?? [];
    expect(day5.some((i) => i.kind === "double_booking" && i.label === "Conflict")).toBe(true);
    expect(day5.find((i) => i.kind === "double_booking")?.detail).toMatch(/2 assignments/);

    expect((res.byCell.get("1|2026-01-06") ?? []).some((i) => i.kind === "double_booking")).toBe(false);
  });

  it("reports availability not available when data cannot be loaded (AC-WSV-4.2)", () => {
    const asg: ScheduleAssignment[] = [
      a({ id: 30, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
    ];
    const res = deriveScheduleConflicts({
      assignments: asg,
      timeOff: [],
      availabilityRules: null,
      availabilityOverrides: null,
      templatesById: templates,
    });
    expect(res.availabilityStatus).toBe("unavailable");
    // no false "unavailable" indicator from missing data
    expect((res.byCell.get("1|2026-01-05") ?? []).some((i) => i.kind === "unavailable")).toBe(false);
  });
});

describe("scheduleViewUtils (WSV-5 CSV export)", () => {
  it("escapes CSV values per RFC 4180", () => {
    expect(csvEscape("plain")).toBe("plain");
    expect(csvEscape("hello, world")).toBe('"hello, world"');
    expect(csvEscape('he said "hi"')).toBe('"he said ""hi"""');
    expect(csvEscape("line1\nline2")).toBe('"line1\nline2"');
    expect(csvEscape(null)).toBe("");
    expect(csvEscape(undefined)).toBe("");
    expect(csvEscape(42)).toBe("42");
  });

  it("builds CSV with header and rows for filtered/rendered assignments", () => {
    const employeesById = new Map<number, EmployeeRef>([
      [1, { id: 1, first_name: "Ada", last_name: "Lovelace", role_id: 10, team_id: 2 }],
      [2, { id: 2, first_name: "Bob", last_name: "Jones", role_id: 11, team_id: 2 }],
    ]);
    const rolesById = new Map<number, { name?: string; code?: string }>([
      [10, { name: "Nurse" }],
      [11, { name: "Tech" }],
    ]);
    const teamsById = new Map<number, { name?: string }>([[2, { name: "ICU" }]]);
    const blockNamesById = new Map<number, string>([[9, "Morning"]]);
    const templatesById = new Map<number, ShiftTemplateRef>([
      [5, { id: 5, name: "AM", code: "AM", shift_block_id: 9, start_time: "06:00:00", end_time: "14:00:00" }],
    ]);

    const filtered: ScheduleAssignment[] = [
      a({ id: 100, employee_id: 1, shift_template_id: 5, date: "2026-01-05" }),
      a({ id: 102, employee_id: null, shift_template_id: 5, date: "2026-01-06" }),
    ];

    const csv = buildScheduleViewCsv({
      context: { siteId: 7, weekStart: "2026-01-05", scheduleId: 77 },
      assignments: filtered,
      employeesById,
      templatesById,
      rolesById,
      teamsById,
      blockNamesById,
    });

    const lines = csv.trim().split("\r\n");
    expect(lines[0]).toBe(
      "site_id,week_start,schedule_id,date,employee_id,employee_name,team,role,shift_template,shift_block,shift_start,shift_end,assignment_status,source",
    );
    expect(lines).toHaveLength(3);
    // first row: assigned Ada
    expect(lines[1]).toContain("7,2026-01-05,77,2026-01-05,1,Ada Lovelace,ICU,Nurse,AM,Morning,06:00,14:00,assigned,manual");
    // second row: open shift
    expect(lines[2]).toContain("7,2026-01-05,77,2026-01-06,,Open shift,,,AM,Morning,06:00,14:00,open,manual");
  });

  it("reflects filter result (only passed assignments exported) and keeps deterministic order", () => {
    const employeesById = new Map<number, EmployeeRef>([
      [1, { id: 1, first_name: "Ada", last_name: "Lovelace", role_id: 10 }],
      [2, { id: 2, first_name: "Bob", last_name: "Jones", role_id: 11 }],
      [3, { id: 3, first_name: "Cara", last_name: "Ng", role_id: 10 }],
    ]);
    const templatesById = new Map<number, ShiftTemplateRef>([
      [5, { id: 5, name: "AM", code: "AM" }],
      [6, { id: 6, name: "Night", code: "N" }],
    ]);
    // Simulate "open only" filter result
    const openOnly = filterScheduleView({
      assignments,
      employees,
      templatesById,
      filters: { ...DEFAULT_SCHEDULE_VIEW_FILTERS, assignmentStatus: "open" },
    });
    const csv = buildScheduleViewCsv({
      context: { siteId: 1, weekStart: "2026-01-05", scheduleId: 77 },
      assignments: openOnly.assignments,
      employeesById,
      templatesById,
      rolesById: new Map(),
      teamsById: new Map(),
      blockNamesById: new Map(),
    });
    const lines = csv.trim().split("\r\n");
    expect(lines).toHaveLength(2); // header + 1 open row
    expect(lines[1]).toContain(",open,");
    expect(lines[1]).toContain(",Open shift,");
    expect(lines[1]).not.toContain("Ada Lovelace");
  });

  it("escapes commas, quotes, and newlines in CSV fields", () => {
    const employeesById = new Map<number, EmployeeRef>([
      [1, { id: 1, display_name: 'Ada, "RN"', role_id: 10, team_id: 2 }],
    ]);
    const templatesById = new Map<number, ShiftTemplateRef>([
      [5, { id: 5, name: "AM, \"Early\"\nShift", code: "AM" }],
    ]);
    const rolesById = new Map<number, { name?: string }>([[10, { name: "Nurse, Lead" }]]);
    const teamsById = new Map<number, { name?: string }>([[2, { name: "ICU, West" }]]);
    const csv = buildScheduleViewCsv({
      context: { siteId: 1, weekStart: "2026-01-05", scheduleId: 9 },
      assignments: [a({ id: 1, employee_id: 1, shift_template_id: 5, date: "2026-01-05" })],
      employeesById,
      templatesById,
      rolesById,
      teamsById,
      blockNamesById: new Map(),
    });
    const lines = csv.trim().split(/\r\n/);
    // Header is clean
    expect(lines[0].startsWith("site_id,")).toBe(true);
    // The row should contain escaped quoted fields
    expect(csv).toContain('"Ada, ""RN"""');
    expect(csv).toContain('"Nurse, Lead"');
    expect(csv).toContain('"ICU, West"');
    expect(csv).toContain('"AM, ""Early""\nShift"');
  });

  it("builds filename with site and week_start", () => {
    expect(scheduleViewCsvFilename(7, "2026-01-05")).toBe("schedule-view-site-7-2026-01-05.csv");
    expect(scheduleViewCsvFilename("  ", "")).toBe("schedule-view-site-unknown-week.csv");
  });
});
