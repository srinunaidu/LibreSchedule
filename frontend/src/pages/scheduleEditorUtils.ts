// SPDX-License-Identifier: Apache-2.0
import type { ScheduleAssignment } from "../api/schedules";

export type ShiftTemplateRef = {
  id: number;
  name?: string;
  code?: string;
  shift_block_id?: number | null;
  start_time?: string | null;
  end_time?: string | null;
  duration_minutes?: number | null;
  break_minutes?: number | null;
  required_skill_id?: number | null;
};

export type EmployeeRef = {
  id: number;
  employee_number?: string;
  first_name?: string;
  last_name?: string;
  display_name?: string;
  team_id?: number | null;
  role_id?: number | null;
  job_role_id?: number | null;
  active?: boolean;
  status?: string;
};

export type DemandRef = {
  date: string;
  team_id: number;
  shift_block_id: number;
  required_headcount: number;
  job_role_id?: number;
};

export type CoverageCell = {
  key: string; // date|shift_block_id
  date: string;
  shiftBlockId: number;
  required: number | null;
  assigned: number;
  source: "solver" | "demand" | "none";
};

export type WarningItem = {
  id: string;
  kind:
    | "duplicate_employee_day"
    | "out_of_week"
    | "invalid_ref"
    | "availability_conflict"
    | "time_off_conflict"
    | "max_hours"
    | "max_consecutive_days";
  message: string;
  assignmentId?: number;
  employeeId?: number | null;
  date?: string;
};

export function isoAddDays(iso: string, days: number): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function weekDays(weekStart: string): string[] {
  return Array.from({ length: 7 }, (_, i) => isoAddDays(weekStart, i));
}

export function dayLabel(iso: string): string {
  const d = new Date(iso + "T00:00:00Z");
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", timeZone: "UTC" });
}

export function shortDay(iso: string): string {
  const d = new Date(iso + "T00:00:00Z");
  return d.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
}

export function employeeName(e: EmployeeRef): string {
  const dn = (e.display_name ?? "").trim();
  if (dn) return dn;
  const name = `${e.first_name ?? ""} ${e.last_name ?? ""}`.trim();
  return name || `Employee #${e.id}`;
}

export function templateLabel(t: ShiftTemplateRef): string {
  return t.name || t.code || `Template #${t.id}`;
}

export function minutesOfTemplate(t: ShiftTemplateRef | undefined): number {
  if (!t) return 0;
  if (typeof t.duration_minutes === "number" && t.duration_minutes > 0) return t.duration_minutes;
  // fallback: compute from start/end if present
  if (t.start_time && t.end_time) {
    const [sh, sm] = t.start_time.split(":").map(Number);
    const [eh, em] = t.end_time.split(":").map(Number);
    if ([sh, sm, eh, em].every((n) => Number.isFinite(n))) {
      let mins = (eh * 60 + em) - (sh * 60 + sm);
      if (mins <= 0) mins += 24 * 60; // crosses midnight
      const br = typeof t.break_minutes === "number" ? t.break_minutes : 0;
      return Math.max(0, mins - br);
    }
  }
  return 0;
}

export function assignmentEmployeeKey(a: ScheduleAssignment): string {
  return a.employee_id === null ? "open" : `e:${a.employee_id}`;
}

export function cellKey(employeeKey: string, date: string): string {
  return `${employeeKey}|${date}`;
}

export function buildAssignmentIndex(assignments: ScheduleAssignment[]): Map<string, ScheduleAssignment[]> {
  const m = new Map<string, ScheduleAssignment[]>();
  for (const a of assignments) {
    const k = cellKey(assignmentEmployeeKey(a), a.date);
    const arr = m.get(k) ?? [];
    arr.push(a);
    m.set(k, arr);
  }
  return m;
}

export type CoverageSource = "solver" | "demand" | "none";

export function computeCoverage(args: {
  days: string[];
  assignments: ScheduleAssignment[];
  templatesById: Map<number, ShiftTemplateRef>;
  shiftBlockIds: number[];
  demand: DemandRef[];
  solverDemand: DemandRef[] | null;
}): { cells: CoverageCell[]; source: CoverageSource } {
  const { days, assignments, templatesById, shiftBlockIds, demand, solverDemand } = args;
  const source: CoverageSource = solverDemand && solverDemand.length > 0 ? "solver" : demand.length > 0 ? "demand" : "none";
  const demandRows = source === "solver" ? (solverDemand ?? []) : demand;
  const requiredMap = new Map<string, number>();
  for (const d of demandRows) {
    const k = `${d.date}|${d.shift_block_id}`;
    requiredMap.set(k, (requiredMap.get(k) ?? 0) + (Number(d.required_headcount) || 0));
  }
  // assigned counts by date+block
  const assignedMap = new Map<string, number>();
  for (const a of assignments) {
    const t = templatesById.get(a.shift_template_id);
    const blockId = t?.shift_block_id;
    if (blockId == null) continue;
    const k = `${a.date}|${blockId}`;
    assignedMap.set(k, (assignedMap.get(k) ?? 0) + 1);
  }
  const cells: CoverageCell[] = [];
  for (const date of days) {
    for (const blockId of shiftBlockIds) {
      const k = `${date}|${blockId}`;
      const required = requiredMap.has(k) ? (requiredMap.get(k) ?? 0) : null;
      const assigned = assignedMap.get(k) ?? 0;
      cells.push({ key: k, date, shiftBlockId: blockId, required, assigned, source });
    }
  }
  return { cells, source };
}

export function computeWarnings(args: {
  assignments: ScheduleAssignment[];
  days: string[];
  templatesById: Map<number, ShiftTemplateRef>;
  employeeIds: Set<number>;
  approvedTimeOff: Array<{ employee_id: number; start_date: string; end_date: string; status: string }>;
  maxHoursPerWeek: number | null;
  maxConsecutiveDays: number | null;
}): WarningItem[] {
  const { assignments, days, templatesById, employeeIds, approvedTimeOff, maxHoursPerWeek, maxConsecutiveDays } = args;
  const warnings: WarningItem[] = [];
  const daySet = new Set(days);
  const byEmployeeDay = new Map<string, number>();
  for (const a of assignments) {
    if (!daySet.has(a.date)) {
      warnings.push({ id: `out-${a.id}`, kind: "out_of_week", message: `Assignment #${a.id} is outside the schedule week (${a.date}).`, assignmentId: a.id, employeeId: a.employee_id, date: a.date });
    }
    if (!templatesById.has(a.shift_template_id)) {
      warnings.push({ id: `ref-${a.id}`, kind: "invalid_ref", message: `Assignment #${a.id} references missing shift template #${a.shift_template_id}.`, assignmentId: a.id, employeeId: a.employee_id, date: a.date });
    }
    if (a.employee_id !== null && !employeeIds.has(a.employee_id)) {
      warnings.push({ id: `eref-${a.id}`, kind: "invalid_ref", message: `Assignment #${a.id} references unknown employee #${a.employee_id}.`, assignmentId: a.id, employeeId: a.employee_id, date: a.date });
    }
    if (a.employee_id !== null) {
      const k = `${a.employee_id}|${a.date}`;
      byEmployeeDay.set(k, (byEmployeeDay.get(k) ?? 0) + 1);
    }
  }
  for (const [k, count] of byEmployeeDay.entries()) {
    if (count > 1) {
      const [emp, date] = k.split("|");
      warnings.push({ id: `dup-${k}`, kind: "duplicate_employee_day", message: `Employee #${emp} has ${count} assignments on ${date}.`, employeeId: Number(emp), date });
    }
  }
  // time off conflicts
  for (const a of assignments) {
    if (a.employee_id === null) continue;
    const conflict = approvedTimeOff.find((r) => r.employee_id === a.employee_id && r.status === "approved" && a.date >= r.start_date && a.date <= r.end_date);
    if (conflict) {
      warnings.push({ id: `toff-${a.id}`, kind: "time_off_conflict", message: `Employee #${a.employee_id} has approved time off on ${a.date} but is assigned.`, assignmentId: a.id, employeeId: a.employee_id, date: a.date });
    }
  }
  // max hours / consecutive days per employee
  const byEmp = new Map<number, ScheduleAssignment[]>();
  for (const a of assignments) {
    if (a.employee_id === null) continue;
    const arr = byEmp.get(a.employee_id) ?? [];
    arr.push(a);
    byEmp.set(a.employee_id, arr);
  }
  for (const [empId, arr] of byEmp.entries()) {
    if (maxHoursPerWeek !== null) {
      let minutes = 0;
      for (const a of arr) minutes += minutesOfTemplate(templatesById.get(a.shift_template_id));
      const hours = minutes / 60;
      if (hours > maxHoursPerWeek + 0.001) {
        warnings.push({ id: `hrs-${empId}`, kind: "max_hours", message: `Employee #${empId} is scheduled for ${hours.toFixed(1)}h, above max ${maxHoursPerWeek}h/week.`, employeeId: empId });
      }
    }
    if (maxConsecutiveDays !== null) {
      const worked = new Set(arr.map((a) => a.date));
      let streak = 0;
      let maxStreak = 0;
      for (const d of days) {
        if (worked.has(d)) { streak += 1; maxStreak = Math.max(maxStreak, streak); }
        else streak = 0;
      }
      if (maxStreak > maxConsecutiveDays) {
        warnings.push({ id: `cons-${empId}`, kind: "max_consecutive_days", message: `Employee #${empId} works ${maxStreak} consecutive days, above max ${maxConsecutiveDays}.`, employeeId: empId });
      }
    }
  }
  // stable sort
  warnings.sort((a, b) => a.kind.localeCompare(b.kind) || (a.date ?? "").localeCompare(b.date ?? "") || (a.employeeId ?? 0) - (b.employeeId ?? 0));
  return warnings;
}

export type AssignmentDiff = {
  added: ScheduleAssignment[];
  removed: ScheduleAssignment[];
  changed: Array<{ before: ScheduleAssignment; after: ScheduleAssignment }>;
};

function diffKey(a: ScheduleAssignment): string {
  // key by employee+date+template for human comparison; id may differ across versions
  return `${a.employee_id ?? "open"}|${a.date}|${a.shift_template_id}`;
}

export function diffAssignments(previous: ScheduleAssignment[], current: ScheduleAssignment[]): AssignmentDiff {
  const prevMap = new Map<string, ScheduleAssignment[]>();
  for (const a of previous) {
    const k = diffKey(a);
    const arr = prevMap.get(k) ?? [];
    arr.push(a);
    prevMap.set(k, arr);
  }
  const currMap = new Map<string, ScheduleAssignment[]>();
  for (const a of current) {
    const k = diffKey(a);
    const arr = currMap.get(k) ?? [];
    arr.push(a);
    currMap.set(k, arr);
  }
  const added: ScheduleAssignment[] = [];
  const removed: ScheduleAssignment[] = [];
  const changed: Array<{ before: ScheduleAssignment; after: ScheduleAssignment }> = [];
  const keys = new Set([...prevMap.keys(), ...currMap.keys()]);
  for (const k of keys) {
    const p = prevMap.get(k) ?? [];
    const c = currMap.get(k) ?? [];
    if (p.length === 0 && c.length > 0) { added.push(...c); continue; }
    if (c.length === 0 && p.length > 0) { removed.push(...p); continue; }
    // same key exists; compare locked/source changes by index
    const n = Math.max(p.length, c.length);
    for (let i = 0; i < n; i++) {
      const before = p[i];
      const after = c[i];
      if (before && after) {
        if (before.locked !== after.locked || before.source !== after.source) changed.push({ before, after });
      } else if (after) added.push(after);
      else if (before) removed.push(before);
    }
  }
  const sortA = (x: ScheduleAssignment[]) => x.sort((a, b) => a.date.localeCompare(b.date) || (a.employee_id ?? -1) - (b.employee_id ?? -1));
  sortA(added); sortA(removed); changed.sort((a, b) => a.after.date.localeCompare(b.after.date));
  return { added, removed, changed };
}

export function summarizeAssignments(assignments: ScheduleAssignment[], templatesById: Map<number, ShiftTemplateRef>) {
  let openShifts = 0;
  let totalMinutes = 0;
  const hoursByEmployee = new Map<number, number>();
  let weekendCount = 0;
  for (const a of assignments) {
    if (a.employee_id === null) openShifts += 1;
    const mins = minutesOfTemplate(templatesById.get(a.shift_template_id));
    totalMinutes += mins;
    if (a.employee_id !== null) hoursByEmployee.set(a.employee_id, (hoursByEmployee.get(a.employee_id) ?? 0) + mins / 60);
    const dow = new Date(a.date + "T00:00:00Z").getUTCDay();
    if (dow === 0 || dow === 6) weekendCount += 1;
  }
  const hours = [...hoursByEmployee.values()];
  const minHours = hours.length ? Math.min(...hours) : null;
  const maxHours = hours.length ? Math.max(...hours) : null;
  const spread = minHours !== null && maxHours !== null ? maxHours - minHours : null;
  return {
    totalAssigned: assignments.length,
    openShifts,
    totalHours: totalMinutes / 60,
    minHours,
    maxHours,
    spread,
    weekendCount,
  };
}
