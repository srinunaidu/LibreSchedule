// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import type { ScheduleAssignment } from "../api/schedules";
import type { EmployeeRef, ShiftTemplateRef } from "./scheduleEditorUtils";
import {
  DEFAULT_SCHEDULE_VIEW_FILTERS,
  filterScheduleView,
  filtersFromSearchParams,
  filtersToSearchParams,
  hasActiveFilters,
} from "./scheduleViewUtils";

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
