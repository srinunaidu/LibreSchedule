// SPDX-License-Identifier: Apache-2.0
import type { ScheduleAssignment } from "../api/schedules";
import type { EmployeeRef, ShiftTemplateRef, DemandRef, CoverageCell } from "./scheduleEditorUtils";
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

export function parseCoverageToggle(value: string | null | undefined): boolean {
  return value === "1" || value === "true";
}

export function coverageToParam(value: boolean): string | null {
  return value ? "1" : null;
}

function asNum(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
  return null;
}

export type SolverRunLike = {
  id: number;
  schedule_id: number | null;
  status?: string;
  result?: Record<string, unknown> | null;
  stats?: Record<string, unknown> | null;
  created_at?: string | null;
};

/**
 * Extract solver demand snapshot rows for a schedule, following B19 precedence:
 * latest solver run for the schedule id that carries a demand snapshot.
 * Returns null when no usable snapshot exists.
 */
export function extractSolverDemandSnapshot(
  runs: SolverRunLike[],
  scheduleId: number,
): DemandRef[] | null {
  const candidates = runs.filter((r) => r.schedule_id === scheduleId);
  // Prefer latest by id desc (stable, mirrors "latest run" rule).
  candidates.sort((a, b) => b.id - a.id);
  for (const r of candidates) {
    const stats = (r.stats ?? r.result ?? null) as Record<string, unknown> | null;
    const snap = (stats?.demand_snapshot ?? stats?.demand ?? stats?.required) as unknown;
    if (!Array.isArray(snap)) continue;
    const rows: DemandRef[] = [];
    for (const it of snap as Array<Record<string, unknown>>) {
      if (!it || typeof it !== "object") continue;
      const date = String(it.date ?? "");
      const team_id = asNum(it.team_id);
      const shift_block_id = asNum(it.shift_block_id);
      const required_headcount = asNum(it.required_headcount ?? it.required ?? it.count);
      if (date && team_id !== null && shift_block_id !== null && required_headcount !== null) {
        rows.push({
          date,
          team_id,
          shift_block_id,
          required_headcount,
          ...(asNum(it.job_role_id) !== null ? { job_role_id: asNum(it.job_role_id) as number } : {}),
        });
      }
    }
    if (rows.length > 0) return rows;
  }
  return null;
}

export type CoverageRow = {
  key: string;
  date: string;
  shiftBlockId: number;
  blockName: string;
  required: number | null;
  assigned: number;
  shortfall: number | null;
  status: "ok" | "shortfall" | "no_target";
};

export function buildCoverageRows(args: {
  cells: CoverageCell[];
  blockNames: Map<number, string>;
}): CoverageRow[] {
  return args.cells.map((c) => {
    const shortfall = c.required !== null ? Math.max(0, c.required - c.assigned) : null;
    const status: CoverageRow["status"] =
      c.required === null ? "no_target" : shortfall !== null && shortfall > 0 ? "shortfall" : "ok";
    return {
      key: c.key,
      date: c.date,
      shiftBlockId: c.shiftBlockId,
      blockName: args.blockNames.get(c.shiftBlockId) ?? `Block #${c.shiftBlockId}`,
      required: c.required,
      assigned: c.assigned,
      shortfall,
      status,
    };
  });
}

// ── WSV-4 conflict / availability indicators (read-only) ─────────────────────

export type TimeOffRef = {
  employee_id: number;
  start_date: string;
  end_date: string;
  status: string;
};

export type AvailabilityRuleRef = {
  employee_id: number;
  weekday: number; // 1=Mon .. 7=Sun
  kind: string; // "available" | "unavailable"
  start_time?: string | null;
  end_time?: string | null;
};

export type AvailabilityOverrideRef = {
  employee_id: number;
  date: string; // YYYY-MM-DD
  kind: string; // "available" | "unavailable"
  start_time?: string | null;
  end_time?: string | null;
};

export type ConflictIndicatorKind = "time_off" | "unavailable" | "double_booking";

export type ConflictIndicator = {
  kind: ConflictIndicatorKind;
  /** Stable, user-visible label (icon text). */
  label: string;
  /** Tooltip / detail text. */
  detail: string;
};

export type ScheduleConflictsResult = {
  /** key: `${employeeId}|${date}` */
  byCell: Map<string, ConflictIndicator[]>;
  /** Whether availability data was loaded successfully. */
  availabilityStatus: "ok" | "unavailable";
};

export function parseConflictsToggle(value: string | null | undefined): boolean {
  return value === "1" || value === "true";
}

export function conflictsToParam(value: boolean): string | null {
  return value ? "1" : null;
}

export function isoWeekday(iso: string): number {
  const day = new Date(iso + "T00:00:00Z").getUTCDay(); // 0 Sun .. 6 Sat
  return day === 0 ? 7 : day;
}

function toMin(t: string | null | undefined): number | null {
  if (typeof t !== "string") return null;
  const m = t.match(/^(\d{2}):(\d{2})/);
  if (!m) return null;
  const hh = Number(m[1]);
  const mm = Number(m[2]);
  if (!Number.isFinite(hh) || !Number.isFinite(mm)) return null;
  return hh * 60 + mm;
}

function windowsOverlap(
  aStart: string | null | undefined,
  aEnd: string | null | undefined,
  bStart: string | null | undefined,
  bEnd: string | null | undefined,
): boolean {
  const as = toMin(aStart);
  const ae = toMin(aEnd);
  const bs = toMin(bStart);
  const be = toMin(bEnd);
  // null/invalid means full-day / unknown window => treat as overlapping (conservative).
  if (as == null || ae == null || bs == null || be == null) return true;
  return !(ae <= bs || be <= as);
}

function normKind(kind: unknown): string {
  return typeof kind === "string" ? kind.toLowerCase() : "";
}

function isApprovedTimeOff(t: TimeOffRef): boolean {
  return normKind(t.status) === "approved";
}

export function timeOffOverlapsDate(t: TimeOffRef, date: string): boolean {
  return isApprovedTimeOff(t) && t.start_date <= date && date <= t.end_date;
}

/**
 * Determine if an employee is marked unavailable on `date` per B08 rules/overrides.
 * - Date overrides take precedence over weekday rules.
 * - An unavailable window that overlaps the shift window (or is full-day) counts.
 * - If shift window is unknown, any unavailable window on that day counts.
 */
export function isUnavailableOnDate(args: {
  employeeId: number;
  date: string;
  rules: AvailabilityRuleRef[];
  overrides: AvailabilityOverrideRef[];
  shiftStart?: string | null;
  shiftEnd?: string | null;
}): boolean {
  const { employeeId, date, rules, overrides, shiftStart, shiftEnd } = args;
  const dayOverrides = overrides.filter((o) => o.employee_id === employeeId && o.date === date);
  if (dayOverrides.length > 0) {
    // Overrides take precedence. If any unavailable override overlaps the shift => unavailable.
    // If there are only "available" overrides, do not treat as unavailable.
    const unav = dayOverrides.filter((o) => normKind(o.kind) === "unavailable");
    if (unav.some((o) => windowsOverlap(o.start_time, o.end_time, shiftStart, shiftEnd))) return true;
    // Overrides exist but none mark unavailable (or they don't overlap) => not unavailable by override.
    return false;
  }

  const weekday = isoWeekday(date);
  const dayRules = rules.filter((r) => r.employee_id === employeeId && Number(r.weekday) === weekday);
  const unavRules = dayRules.filter((r) => normKind(r.kind) === "unavailable");
  return unavRules.some((r) => windowsOverlap(r.start_time, r.end_time, shiftStart, shiftEnd));
}

export function deriveScheduleConflicts(args: {
  /** All loaded assignments for the schedule (unfiltered) so double-booking is detected reliably. */
  assignments: ScheduleAssignment[];
  timeOff: TimeOffRef[];
  availabilityRules: AvailabilityRuleRef[] | null;
  availabilityOverrides: AvailabilityOverrideRef[] | null;
  templatesById: Map<number, ShiftTemplateRef>;
  /** When provided, limit output to these employee ids (still detect conflicts from loaded assignments). */
  visibleEmployeeIds?: Set<number> | null;
}): ScheduleConflictsResult {
  const { assignments, timeOff, availabilityRules, availabilityOverrides, templatesById, visibleEmployeeIds } = args;
  const byCell = new Map<string, ConflictIndicator[]>();
  const availabilityStatus: ScheduleConflictsResult["availabilityStatus"] =
    availabilityRules === null || availabilityOverrides === null ? "unavailable" : "ok";

  const push = (employeeId: number, date: string, indicator: ConflictIndicator) => {
    if (visibleEmployeeIds && !visibleEmployeeIds.has(employeeId)) return;
    const key = `${employeeId}|${date}`;
    const arr = byCell.get(key) ?? [];
    // de-dupe by kind+detail
    if (!arr.some((x) => x.kind === indicator.kind && x.detail === indicator.detail)) arr.push(indicator);
    byCell.set(key, arr);
  };

  // Double-booking: same employee assigned more than once on same date within loaded schedule.
  const counts = new Map<string, number>();
  for (const a of assignments) {
    if (a.employee_id === null) continue;
    const key = `${a.employee_id}|${a.date}`;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  for (const [key, count] of counts.entries()) {
    if (count <= 1) continue;
    const [empStr, date] = key.split("|");
    const employeeId = Number(empStr);
    push(employeeId, date, {
      kind: "double_booking",
      label: "Conflict",
      detail: `Double-booked: ${count} assignments on ${date}`,
    });
  }

  // Time-off overlap (approved).
  for (const a of assignments) {
    if (a.employee_id === null) continue;
    const match = timeOff.find((t) => t.employee_id === a.employee_id && timeOffOverlapsDate(t, a.date));
    if (match) {
      push(a.employee_id, a.date, {
        kind: "time_off",
        label: "Approved time off",
        detail: `Approved time off (${match.start_date}–${match.end_date})`,
      });
    }
  }

  // Availability (only when data is available).
  if (availabilityRules !== null && availabilityOverrides !== null) {
    for (const a of assignments) {
      if (a.employee_id === null) continue;
      const t = templatesById.get(a.shift_template_id);
      const unavailable = isUnavailableOnDate({
        employeeId: a.employee_id,
        date: a.date,
        rules: availabilityRules,
        overrides: availabilityOverrides,
        shiftStart: t?.start_time ?? null,
        shiftEnd: t?.end_time ?? null,
      });
      if (unavailable) {
        push(a.employee_id, a.date, {
          kind: "unavailable",
          label: "Unavailable",
          detail: "Marked unavailable by availability rule/override",
        });
      }
    }
  }

  // Stable ordering of indicators per cell.
  const order: Record<ConflictIndicatorKind, number> = { double_booking: 0, time_off: 1, unavailable: 2 };
  for (const arr of byCell.values()) {
    arr.sort((a, b) => (order[a.kind] - order[b.kind]) || a.label.localeCompare(b.label));
  }

  return { byCell, availabilityStatus };
}

// ── WSV-5: CSV export (RFC 4180) ─────────────────────────────────────────

export function csvEscape(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

export type ScheduleViewCsvContext = {
  siteId: string | number;
  weekStart: string;
  scheduleId: number | null;
};

export function buildScheduleViewCsv(args: {
  context: ScheduleViewCsvContext;
  assignments: ScheduleAssignment[];
  employeesById: Map<number, EmployeeRef>;
  templatesById: Map<number, ShiftTemplateRef>;
  rolesById: Map<number, { name?: string; code?: string }>;
  teamsById: Map<number, { name?: string; code?: string }>;
  blockNamesById: Map<number, string>;
}): string {
  const { context, assignments, employeesById, templatesById, rolesById, teamsById, blockNamesById } = args;

  const header = [
    "site_id",
    "week_start",
    "schedule_id",
    "date",
    "employee_id",
    "employee_name",
    "team",
    "role",
    "shift_template",
    "shift_block",
    "shift_start",
    "shift_end",
    "assignment_status",
    "source",
  ];

  const rows = [...assignments].sort((a, b) => {
    if (a.date !== b.date) return a.date.localeCompare(b.date);
    const ea = a.employee_id === null ? Number.POSITIVE_INFINITY : a.employee_id;
    const eb = b.employee_id === null ? Number.POSITIVE_INFINITY : b.employee_id;
    if (ea !== eb) return ea - eb;
    if (a.shift_template_id !== b.shift_template_id) return a.shift_template_id - b.shift_template_id;
    return a.id - b.id;
  });

  const lines: string[] = [header.join(",")];

  for (const a of rows) {
    const emp = a.employee_id != null ? employeesById.get(a.employee_id) : undefined;
    const tpl = templatesById.get(a.shift_template_id);
    const roleId = emp ? employeeRoleId(emp) : null;
    const role = roleId != null ? rolesById.get(roleId) : undefined;
    const teamId = emp?.team_id ?? null;
    const team = teamId != null ? teamsById.get(Number(teamId)) : undefined;
    const blockId = tpl?.shift_block_id;
    const blockName = blockId != null ? (blockNamesById.get(Number(blockId)) ?? String(blockId)) : "";
    const status = a.employee_id === null ? "open" : "assigned";

    const start = (tpl?.start_time ?? "").toString().slice(0, 5);
    const end = (tpl?.end_time ?? "").toString().slice(0, 5);
    const cols: Array<string | number | null | undefined> = [
      context.siteId,
      context.weekStart,
      context.scheduleId ?? "",
      a.date,
      a.employee_id ?? "",
      a.employee_id === null ? "Open shift" : (emp ? employeeName(emp) : `Employee #${a.employee_id}`),
      team ? (team.name ?? team.code ?? String(teamId)) : (teamId != null ? String(teamId) : ""),
      role ? (role.name ?? role.code ?? String(roleId)) : (roleId != null ? String(roleId) : ""),
      tpl ? templateLabel(tpl) : `Template #${a.shift_template_id}`,
      blockName,
      start,
      end,
      status,
      a.source ?? "",
    ];
    lines.push(cols.map(csvEscape).join(","));
  }

  // RFC 4180: lines end with CRLF is common, but LF is widely accepted; use CRLF for strictness.
  return lines.join("\r\n") + "\r\n";
}

export function scheduleViewCsvFilename(siteId: string | number, weekStart: string): string {
  const clean = (v: string | number, fallback: string) => {
    const s = String(v ?? "").trim();
    if (!s) return fallback;
    const safe = s.replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
    return safe || fallback;
  };
  return `schedule-view-site-${clean(siteId, "unknown")}-${clean(weekStart, "week")}.csv`;
}
