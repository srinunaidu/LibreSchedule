// SPDX-License-Identifier: Apache-2.0
import type { ScheduleAssignment } from "../api/schedules";
import type { EmployeeRef, ShiftTemplateRef } from "./scheduleEditorUtils";
import { employeeName, templateLabel } from "./scheduleEditorUtils";

export type AssignmentStatusFilter = "all" | "assigned" | "open";

export type ScheduleViewFilters = {
  employeeId: number | null;
  roleId: number | null;
  shiftTemplateId: number | null;
  assignmentStatus: AssignmentStatusFilter;
  query: string;
};

export const DEFAULT_SCHEDULE_VIEW_FILTERS: ScheduleViewFilters = {
  employeeId: null,
  roleId: null,
  shiftTemplateId: null,
  assignmentStatus: "all",
  query: "",
};

export function normalizeAssignmentStatus(value: string | null | undefined): AssignmentStatusFilter {
  if (value === "assigned" || value === "open") return value;
  return "all";
}

export function parsePositiveInt(value: string | null | undefined): number | null {
  if (value == null || value === "") return null;
  const n = Number(value);
  if (!Number.isInteger(n) || n <= 0) return null;
  return n;
}

export function filtersFromSearchParams(params: URLSearchParams): ScheduleViewFilters {
  return {
    employeeId: parsePositiveInt(params.get("employee_id")),
    roleId: parsePositiveInt(params.get("role_id")),
    shiftTemplateId: parsePositiveInt(params.get("shift_template_id")),
    assignmentStatus: normalizeAssignmentStatus(params.get("assignment_status")),
    query: (params.get("q") ?? "").trim(),
  };
}

export function filtersToSearchParams(
  existing: URLSearchParams,
  filters: ScheduleViewFilters,
): URLSearchParams {
  const next = new URLSearchParams(existing);
  const setOrDelete = (key: string, value: string | null) => {
    if (value) next.set(key, value);
    else next.delete(key);
  };
  setOrDelete("employee_id", filters.employeeId != null ? String(filters.employeeId) : null);
  setOrDelete("role_id", filters.roleId != null ? String(filters.roleId) : null);
  setOrDelete("shift_template_id", filters.shiftTemplateId != null ? String(filters.shiftTemplateId) : null);
  setOrDelete("assignment_status", filters.assignmentStatus !== "all" ? filters.assignmentStatus : null);
  setOrDelete("q", filters.query.trim() ? filters.query.trim() : null);
  return next;
}

export function hasActiveFilters(filters: ScheduleViewFilters): boolean {
  return (
    filters.employeeId != null ||
    filters.roleId != null ||
    filters.shiftTemplateId != null ||
    filters.assignmentStatus !== "all" ||
    filters.query.trim().length > 0
  );
}

export function employeeRoleId(e: EmployeeRef): number | null {
  const rid = e.role_id ?? e.job_role_id ?? null;
  if (rid == null) return null;
  const n = Number(rid);
  return Number.isFinite(n) ? n : null;
}

export function assignmentMatchesStatus(
  a: ScheduleAssignment,
  status: AssignmentStatusFilter,
): boolean {
  if (status === "open") return a.employee_id === null;
  if (status === "assigned") return a.employee_id !== null;
  return true;
}

export function matchesQuery(
  query: string,
  args: { employee?: EmployeeRef | null; template?: ShiftTemplateRef | null; assignment?: ScheduleAssignment | null },
): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;

  if (args.employee) {
    const name = employeeName(args.employee).toLowerCase();
    if (name.includes(q)) return true;
    if (String(args.employee.id).includes(q)) return true;
    const dn = (args.employee.display_name ?? "").toLowerCase();
    if (dn && dn.includes(q)) return true;
    const fn = (args.employee.first_name ?? "").toLowerCase();
    const ln = (args.employee.last_name ?? "").toLowerCase();
    if (fn && fn.includes(q)) return true;
    if (ln && ln.includes(q)) return true;
    if (`${fn} ${ln}`.trim().includes(q)) return true;
  }

  if (args.template) {
    const label = templateLabel(args.template).toLowerCase();
    if (label.includes(q)) return true;
    if ((args.template.code ?? "").toLowerCase().includes(q)) return true;
    if ((args.template.name ?? "").toLowerCase().includes(q)) return true;
  }

  if (args.assignment) {
    if (String(args.assignment.id).includes(q)) return true;
  }

  return false;
}

export type FilteredScheduleView = {
  assignments: ScheduleAssignment[];
  visibleEmployees: EmployeeRef[];
  visibleOpenAssignments: ScheduleAssignment[];
};

export function filterScheduleView(args: {
  assignments: ScheduleAssignment[];
  employees: EmployeeRef[];
  templatesById: Map<number, ShiftTemplateRef>;
  filters: ScheduleViewFilters;
}): FilteredScheduleView {
  const { assignments, employees, templatesById, filters } = args;
  const q = filters.query.trim().toLowerCase();

  // 1) assignment-level filters (status, shift template, employee id for assigned rows)
  const assignmentFiltered = assignments.filter((a) => {
    if (!assignmentMatchesStatus(a, filters.assignmentStatus)) return false;
    if (filters.shiftTemplateId != null && a.shift_template_id !== filters.shiftTemplateId) return false;
    if (filters.employeeId != null) {
      // When a specific employee is selected, only their assignments match.
      // Open (null) assignments do not belong to that employee.
      if (a.employee_id !== filters.employeeId) return false;
    }
    return true;
  });

  // 2) determine which employees are eligible by row-level filters (employee, role, query)
  const eligibleEmployees = employees.filter((e) => {
    if (filters.employeeId != null && e.id !== filters.employeeId) return false;
    if (filters.roleId != null && employeeRoleId(e) !== filters.roleId) return false;
    return true;
  });

  // 3) query filter: employee name/id matches OR has any matching assignment (by shift label)
  const visibleEmployees = eligibleEmployees.filter((e) => {
    if (!q) return true;
    if (matchesQuery(q, { employee: e })) return true;
    // match if any of this employee's filtered assignments match the shift label
    return assignmentFiltered.some((a) => {
      if (a.employee_id !== e.id) return false;
      const t = templatesById.get(a.shift_template_id);
      return matchesQuery(q, { template: t ?? null, assignment: a });
    });
  });

  const visibleEmployeeIds = new Set(visibleEmployees.map((e) => e.id));

  // 4) final assignment list: keep assignments that belong to visible employees or are open
  const visibleAssignments = assignmentFiltered.filter((a) => {
    if (a.employee_id === null) return true;
    return visibleEmployeeIds.has(a.employee_id);
  });

  // 5) open-shift visibility (open row) respects status, shift template, query (shift label), employee filter
  let visibleOpenAssignments = visibleAssignments.filter((a) => a.employee_id === null);
  if (filters.employeeId != null) {
    // specific employee selected => hide open row (open shifts are not that employee)
    visibleOpenAssignments = [];
  }
  if (q) {
    // If query was provided, keep open assignments that match shift label OR allow if query matches "open"
    const openLabelMatches = "open".includes(q) || "unassigned".includes(q) || "open shift".includes(q);
    visibleOpenAssignments = visibleOpenAssignments.filter((a) => {
      const t = templatesById.get(a.shift_template_id);
      return openLabelMatches || matchesQuery(q, { template: t ?? null, assignment: a });
    });
    // If the open label itself matches but there were no open assignments, that's fine (empty).
  }

  // Also apply query to per-cell visibility for employee assignments: if query matches a specific
  // shift label but not the employee, we already included the employee row; keep only matching cells?
  // AC says "filters visible employees/rows..." so row-level is primary. Keep cell filtering simple:
  // when query is present, show assignments whose employee matched OR whose shift label matched.
  const finalAssignments = visibleAssignments.filter((a) => {
    if (!q) return true;
    if (a.employee_id === null) {
      // handled above
      return visibleOpenAssignments.some((o) => o.id === a.id);
    }
    const emp = visibleEmployees.find((e) => e.id === a.employee_id);
    if (!emp) return false;
    const empMatches = matchesQuery(q, { employee: emp });
    if (empMatches) return true; // employee name/id matched => show all their (already control-filtered) assignments
    const t = templatesById.get(a.shift_template_id);
    return matchesQuery(q, { template: t ?? null, assignment: a });
  });

  const finalOpen = finalAssignments.filter((a) => a.employee_id === null);

  return {
    assignments: finalAssignments,
    visibleEmployees,
    visibleOpenAssignments: finalOpen,
  };
}

export function countActiveFilters(filters: ScheduleViewFilters): number {
  let n = 0;
  if (filters.employeeId != null) n++;
  if (filters.roleId != null) n++;
  if (filters.shiftTemplateId != null) n++;
  if (filters.assignmentStatus !== "all") n++;
  if (filters.query.trim()) n++;
  return n;
}
