// SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { demandApi, type DemandRow } from "../api/demand";
import { availabilityApi } from "../api/availability";
import { orgApi } from "../api/org";
import { schedulesApi, type Schedule, type ScheduleAssignment, type SolverRun, type TimeOffRequest } from "../api/schedules";
import { workforceApi } from "../api/workforce";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button } from "../components/ui";
import { strings } from "../i18n/strings";
import {
  computeCoverage,
  dayLabel,
  employeeName,
  shortDay,
  templateLabel,
  weekDays,
  type DemandRef,
  type EmployeeRef,
  type ShiftTemplateRef,
} from "./scheduleEditorUtils";
import {
  buildCoverageRows,
  buildScheduleViewCsv,
  conflictsToParam,
  coverageToParam,
  deriveScheduleConflicts,
  employeeRoleId,
  extractSolverDemandSnapshot,
  filterScheduleView,
  filtersFromSearchParams,
  filtersToSearchParams,
  hasActiveFilters,
  normalizeAssignmentStatus,
  parseConflictsToggle,
  parseCoverageToggle,
  parsePositiveInt,
  scheduleViewCsvFilename,
  type AvailabilityOverrideRef,
  type AvailabilityRuleRef,
  type ScheduleViewFilters,
} from "./scheduleViewUtils";
import {
  buildPresetPayload,
  deleteScheduleViewPreset,
  loadScheduleViewPresets,
  presetToSearchParams,
  saveScheduleViewPreset,
  type ScheduleViewPreset,
} from "./scheduleViewPresets";

type Opt = { id: number; name: string; code?: string; site_id?: number; color?: string | null };

function isoMonday(d: Date): string {
  const x = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const day = x.getUTCDay() || 7; // Mon=1..Sun=7
  if (day !== 1) x.setUTCDate(x.getUTCDate() - (day - 1));
  return x.toISOString().slice(0, 10);
}

function addDays(iso: string, days: number): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function fmtTime(v: unknown): string {
  if (typeof v !== "string" || !v) return "";
  // HH:MM:SS or HH:MM
  const m = v.match(/^(\d{2}:\d{2})/);
  return m ? m[1] : v;
}

function timeRange(t: ShiftTemplateRef | undefined): string {
  if (!t) return "";
  const s = fmtTime(t.start_time);
  const e = fmtTime(t.end_time);
  if (s && e) return `${s}–${e}`;
  return s || e || "";
}

const PALETTE = [
  "#1f77b4",
  "#2ca02c",
  "#d97706",
  "#7c3aed",
  "#0f766e",
  "#c2410c",
  "#2563eb",
  "#be185d",
  "#4d7c0f",
  "#0891b2",
  "#9333ea",
  "#b45309",
];

function colorForTemplate(id: number): string {
  const n = Math.abs(Number(id) || 0);
  return PALETTE[n % PALETTE.length];
}

function contrastText(hex: string): string {
  const h = hex.replace("#", "");
  if (h.length !== 6) return "#1b2a3a";
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  const yiq = (r * 299 + g * 587 + b * 114) / 1000;
  return yiq >= 140 ? "#1b2a3a" : "#ffffff";
}

export function ScheduleWeekViewPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const searchParamsRef = useRef(searchParams);
  useEffect(() => { searchParamsRef.current = searchParams; }, [searchParams]);
  const todayMonday = useMemo(() => isoMonday(new Date()), []);
  const presetUserKey = user ? String(user.id) : "anon";

  const siteId = searchParams.get("site_id") ?? "";
  const weekStart = searchParams.get("week_start") || todayMonday;
  const teamId = searchParams.get("team_id") ?? "";
  const status = searchParams.get("status") || "published";
  const showCoverage = parseCoverageToggle(searchParams.get("show_coverage"));
  const showConflicts = parseConflictsToggle(searchParams.get("show_conflicts"));

  const filters = useMemo<ScheduleViewFilters>(() => filtersFromSearchParams(searchParams), [searchParams]);

  const [searchDraft, setSearchDraft] = useState(filters.query);
  const debounceRef = useRef<number | null>(null);

  // Keep draft in sync when URL changes externally (e.g. clear filters / chip remove).
  useEffect(() => {
    setSearchDraft(filters.query);
  }, [filters.query]);

  const [sites, setSites] = useState<Opt[]>([]);
  const [teams, setTeams] = useState<Opt[]>([]);
  const [employees, setEmployees] = useState<EmployeeRef[]>([]);
  const [templates, setTemplates] = useState<ShiftTemplateRef[]>([]);
  const [roles, setRoles] = useState<Opt[]>([]);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [assignments, setAssignments] = useState<ScheduleAssignment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bootstrapped, setBootstrapped] = useState(false);
  // WSV-3 coverage overlay (read-only, loaded only when toggle is on)
  const [shiftBlocks, setShiftBlocks] = useState<Array<{ id: number; name: string }>>([]);
  const [solverRuns, setSolverRuns] = useState<SolverRun[]>([]);
  const [demandRows, setDemandRows] = useState<DemandRef[]>([]);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [coverageError, setCoverageError] = useState<string | null>(null);
  // WSV-4 conflict/availability indicators (read-only, loaded only when toggle is on)
  const [timeOffRequests, setTimeOffRequests] = useState<TimeOffRequest[]>([]);
  const [availabilityRules, setAvailabilityRules] = useState<AvailabilityRuleRef[] | null>(null);
  const [availabilityOverrides, setAvailabilityOverrides] = useState<AvailabilityOverrideRef[] | null>(null);
  const [conflictsLoading, setConflictsLoading] = useState(false);
  const [conflictsError, setConflictsError] = useState<string | null>(null);

  // WSV-6 saved view presets (localStorage, per user)
  const [presets, setPresets] = useState<ScheduleViewPreset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [presetNotice, setPresetNotice] = useState<string | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);

  useEffect(() => {
    setPresets(loadScheduleViewPresets(presetUserKey));
    setSelectedPresetId("");
    setPresetNotice(null);
    setPresetError(null);
  }, [presetUserKey]);

  const days = useMemo(() => weekDays(weekStart), [weekStart]);

  function updateParams(patch: Record<string, string>) {
    const next = new URLSearchParams(searchParamsRef.current);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    // always keep explicit defaults stable
    if (!next.get("week_start")) next.set("week_start", todayMonday);
    if (!next.get("status")) next.set("status", "published");
    setSearchParams(next, { replace: true });
  }

  function updateFilters(patch: Partial<ScheduleViewFilters>) {
    const current = filtersFromSearchParams(searchParamsRef.current);
    const merged: ScheduleViewFilters = { ...current, ...patch };
    // normalize
    merged.query = merged.query.trim();
    merged.assignmentStatus = normalizeAssignmentStatus(merged.assignmentStatus);
    merged.employeeId = merged.employeeId != null && merged.employeeId > 0 ? merged.employeeId : null;
    merged.roleId = merged.roleId != null && merged.roleId > 0 ? merged.roleId : null;
    merged.shiftTemplateId = merged.shiftTemplateId != null && merged.shiftTemplateId > 0 ? merged.shiftTemplateId : null;

    const next = filtersToSearchParams(searchParamsRef.current, merged);
    // preserve defaults
    if (!next.get("week_start")) next.set("week_start", todayMonday);
    if (!next.get("status")) next.set("status", "published");
    setSearchParams(next, { replace: true });
  }

  function clearFilters() {
    // Preserve site/week; reset to defaults (team/status/filters).
    const next = new URLSearchParams();
    if (siteId) next.set("site_id", siteId);
    next.set("week_start", weekStart || todayMonday);
    next.set("status", "published");
    // team + WSV-2 filters intentionally omitted (defaults)
    if (showCoverage) next.set("show_coverage", "1");
    setSearchParams(next, { replace: true });
    setSearchDraft("");
  }

  function saveCurrentPreset() {
    setPresetNotice(null);
    setPresetError(null);
    const payload = buildPresetPayload({
      siteId,
      teamId,
      status,
      filters,
      showCoverage,
    });
    const res = saveScheduleViewPreset(presetUserKey, presetName, payload);
    if (!res.ok) {
      setPresetError(strings.scheduleView.presetNameRequired);
      return;
    }
    setPresets(res.presets);
    setSelectedPresetId(res.preset.id);
    setPresetName(res.preset.name);
    setPresetNotice(strings.scheduleView.presetSaved);
  }

  function applySelectedPreset() {
    setPresetNotice(null);
    setPresetError(null);
    const preset = presets.find((p) => p.id === selectedPresetId);
    if (!preset) return;
    const next = presetToSearchParams(searchParamsRef.current, preset, todayMonday);
    // Keep shareable defaults stable.
    if (!next.get("week_start")) next.set("week_start", todayMonday);
    if (!next.get("status")) next.set("status", "published");
    setSearchParams(next, { replace: true });
    setSearchDraft(preset.payload.filters.query);
    setPresetNotice(strings.scheduleView.presetApplied);
  }

  function deleteSelectedPreset() {
    setPresetNotice(null);
    setPresetError(null);
    if (!selectedPresetId) return;
    const next = deleteScheduleViewPreset(presetUserKey, selectedPresetId);
    setPresets(next);
    setSelectedPresetId("");
    setPresetNotice(strings.scheduleView.presetDeleted);
  }

  function onSearchChange(value: string) {
    setSearchDraft(value);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      updateFilters({ query: value });
    }, 300);
  }

  useEffect(() => {
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, []);

  // Bootstrap reference data (sites/teams/roles/templates). Employees loaded per site.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [sitesRes, teamsRes, rolesRes, tmplRes] = await Promise.all([
        orgApi.list("sites", { page: 1, page_size: 200, include_archived: false }),
        orgApi.list("teams", { page: 1, page_size: 500, include_archived: false }),
        orgApi.list("job-roles", { page: 1, page_size: 500, include_archived: false }),
        orgApi.list("shift-templates", { page: 1, page_size: 500, include_archived: false }),
      ]);
      if (cancelled) return;
      const siteItems = sitesRes.ok ? (sitesRes.data.items as Opt[]) : [];
      setSites(siteItems);
      setTeams(teamsRes.ok ? (teamsRes.data.items as Opt[]) : []);
      setRoles(rolesRes.ok ? (rolesRes.data.items as Opt[]) : []);
      setTemplates(tmplRes.ok ? (tmplRes.data.items as unknown as ShiftTemplateRef[]) : []);

      // Default site if missing
      if (!searchParams.get("site_id") && siteItems.length > 0) {
        const next = new URLSearchParams(searchParams);
        next.set("site_id", String(siteItems[0].id));
        if (!next.get("week_start")) next.set("week_start", todayMonday);
        if (!next.get("status")) next.set("status", "published");
        setSearchParams(next, { replace: true });
      } else {
        // ensure defaults are present in URL for shareability
        const next = new URLSearchParams(searchParams);
        let changed = false;
        if (!next.get("week_start")) { next.set("week_start", todayMonday); changed = true; }
        if (!next.get("status")) { next.set("status", "published"); changed = true; }
        if (changed) setSearchParams(next, { replace: true });
      }
      setBootstrapped(true);
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Load employees for selected site (or all). Re-load when site changes.
  useEffect(() => {
    if (!bootstrapped) return;
    let cancelled = false;
    (async () => {
      const params: Record<string, unknown> = { page: 1, page_size: 500, include_archived: false };
      if (siteId) params.site_id = Number(siteId);
      const res = await workforceApi.listEmployees(params);
      if (cancelled) return;
      if (res.ok) setEmployees(res.data.items as unknown as EmployeeRef[]);
      else setEmployees([]);
    })();
    return () => { cancelled = true; };
  }, [bootstrapped, siteId]);

  // Load schedule + assignments for site/week/status.
  useEffect(() => {
    if (!bootstrapped) return;
    if (!siteId) {
      setSchedule(null);
      setAssignments([]);
      return;
    }
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      const listRes = await schedulesApi.list({ site_id: siteId, week_start: weekStart, status });
      if (cancelled) return;
      if (!listRes.ok) {
        setError(listRes.error.detail ?? strings.scheduleView.loadError);
        setSchedule(null);
        setAssignments([]);
        setLoading(false);
        return;
      }
      // pick latest version for the week/status
      const items = [...listRes.data.items].sort((a, b) => b.version - a.version || b.id - a.id);
      const match = items[0] ?? null;
      setSchedule(match);
      if (!match) {
        setAssignments([]);
        setLoading(false);
        return;
      }
      const aRes = await schedulesApi.listAssignments(match.id);
      if (cancelled) return;
      if (!aRes.ok) {
        setError(aRes.error.detail ?? strings.scheduleView.loadError);
        setAssignments([]);
      } else {
        setAssignments(aRes.data.items);
      }
      setLoading(false);
    })();
    return () => { cancelled = true; };
  }, [bootstrapped, siteId, weekStart, status]);

  // WSV-3: load coverage inputs only when overlay is enabled.
  useEffect(() => {
    if (!bootstrapped || !showCoverage || !siteId) {
      if (!showCoverage) {
        setCoverageError(null);
        setCoverageLoading(false);
      }
      return;
    }
    let cancelled = false;
    (async () => {
      setCoverageLoading(true);
      setCoverageError(null);
      const [blocksRes, solverRes, demRes] = await Promise.all([
        orgApi.list("shift-blocks", { page: 1, page_size: 200, site_id: Number(siteId) }),
        schedule ? schedulesApi.listSolverRuns({ schedule_id: schedule.id }) : Promise.resolve(null),
        demandApi.list({ site_id: Number(siteId), page: 1, page_size: 500 }),
      ]);
      if (cancelled) return;

      if (blocksRes.ok) {
        setShiftBlocks(((blocksRes.data.items ?? []) as Array<Record<string, unknown>>).map((r) => ({
          id: Number(r.id),
          name: String(r.name ?? r.code ?? r.id),
        })));
      } else {
        setShiftBlocks([]);
      }

      if (solverRes && solverRes.ok) setSolverRuns((solverRes.data.items ?? []) as SolverRun[]);
      else setSolverRuns([]);

      if (demRes.ok) {
        const weekEnd = addDays(weekStart, 6);
        const rows = ((demRes.data.items ?? []) as DemandRow[]).filter((r) => r.date >= weekStart && r.date <= weekEnd);
        const filtered = rows.filter((r) => {
          if (teamId && String(r.team_id) !== String(teamId)) return false;
          if (filters.roleId != null && Number(r.job_role_id) !== Number(filters.roleId)) return false;
          return true;
        });
        setDemandRows(filtered.map((r) => ({
          date: r.date,
          team_id: r.team_id,
          shift_block_id: r.shift_block_id,
          required_headcount: r.required_headcount,
          job_role_id: r.job_role_id,
        })));
      } else {
        setDemandRows([]);
        // Demand is the fallback source; surface error but keep overlay renderable (solver may still apply).
        setCoverageError(demRes.error.detail ?? strings.scheduleView.loadError);
      }

      if (blocksRes && !blocksRes.ok && !demRes.ok) {
        setCoverageError(blocksRes.error.detail ?? demRes.error.detail ?? strings.scheduleView.loadError);
      }
      setCoverageLoading(false);
    })();
    return () => { cancelled = true; };
  }, [bootstrapped, showCoverage, siteId, schedule?.id, weekStart, teamId, filters.roleId, schedule]);


  const templatesById = useMemo(() => {
    const m = new Map<number, ShiftTemplateRef>();
    for (const t of templates) m.set(Number(t.id), t);
    return m;
  }, [templates]);

  const rolesById = useMemo(() => {
    const m = new Map<number, Opt>();
    for (const r of roles) m.set(Number(r.id), r);
    return m;
  }, [roles]);

  const filteredTeams = useMemo(() => {
    if (!siteId) return teams;
    return teams.filter((t) => String(t.site_id ?? "") === String(siteId));
  }, [teams, siteId]);

  // Employees scoped to team/site. Keep stable ordering by name.
  const scopedEmployees = useMemo(() => {
    let rows = employees;
    if (teamId) rows = rows.filter((e) => String(e.team_id ?? "") === String(teamId));
    return [...rows].sort((a, b) => employeeName(a).localeCompare(employeeName(b)) || a.id - b.id);
  }, [employees, teamId]);

  // WSV-4: load time-off + availability when conflicts toggle is on.
  useEffect(() => {
    if (!bootstrapped || !showConflicts || !siteId) {
      if (!showConflicts) {
        setConflictsError(null);
        setConflictsLoading(false);
        // Keep last loaded data out of the way? leave as-is; indicator computation will be gated by toggle.
      }
      return;
    }
    let cancelled = false;
    (async () => {
      setConflictsLoading(true);
      setConflictsError(null);

      const weekEnd = addDays(weekStart, 6);
      const timeOffRes = await schedulesApi.listTimeOffRequests({
        status: "approved",
        site_id: Number(siteId),
        from: weekStart,
        to: weekEnd,
        page: 1,
        page_size: 200,
      });

      if (cancelled) return;
      if (timeOffRes.ok) {
        const items = (timeOffRes.data as unknown as { items?: TimeOffRequest[] }).items ?? [];
        setTimeOffRequests(items as TimeOffRequest[]);
      } else {
        setTimeOffRequests([]);
        setConflictsError(timeOffRes.error.detail ?? strings.scheduleView.conflictsLoadError);
      }

      // Availability: per-employee endpoints (B08). Load for scoped employees (site/team scope).
      const empIds = [...new Set(scopedEmployees.map((e) => e.id))].filter((n) => Number.isFinite(n) && n > 0);
      if (empIds.length === 0) {
        setAvailabilityRules([]);
        setAvailabilityOverrides([]);
        setConflictsLoading(false);
        return;
      }

      const MAX_EMPLOYEES = 200;
      const ids = empIds.slice(0, MAX_EMPLOYEES);
      try {
        const results = await Promise.all(ids.map(async (id) => {
          const [rulesRes, overridesRes] = await Promise.all([
            availabilityApi.listRules(id),
            availabilityApi.listOverrides(id),
          ]);
          return { id, rulesRes, overridesRes };
        }));
        if (cancelled) return;

        let anyFailed = false;
        const rules: AvailabilityRuleRef[] = [];
        const overrides: AvailabilityOverrideRef[] = [];
        for (const r of results) {
          if (r.rulesRes.ok) {
            const items = Array.isArray(r.rulesRes.data) ? r.rulesRes.data : ((r.rulesRes.data as unknown as { items?: unknown[] })?.items ?? []);
            for (const it of items as Array<Record<string, unknown>>) {
              rules.push({
                employee_id: Number(it.employee_id ?? r.id),
                weekday: Number(it.weekday ?? 0),
                kind: String(it.kind ?? ""),
                start_time: (it.start_time as string | null) ?? null,
                end_time: (it.end_time as string | null) ?? null,
              });
            }
          } else {
            anyFailed = true;
          }
          if (r.overridesRes.ok) {
            const items = Array.isArray(r.overridesRes.data) ? r.overridesRes.data : ((r.overridesRes.data as unknown as { items?: unknown[] })?.items ?? []);
            for (const it of items as Array<Record<string, unknown>>) {
              overrides.push({
                employee_id: Number(it.employee_id ?? r.id),
                date: String(it.date ?? ""),
                kind: String(it.kind ?? ""),
                start_time: (it.start_time as string | null) ?? null,
                end_time: (it.end_time as string | null) ?? null,
              });
            }
          } else {
            anyFailed = true;
          }
        }

        if (anyFailed) {
          // Do not claim availability is known when data couldn't be loaded.
          setAvailabilityRules(null);
          setAvailabilityOverrides(null);
          setConflictsError((prev) => prev ?? strings.scheduleView.availabilityNotAvailable);
        } else {
          setAvailabilityRules(rules);
          setAvailabilityOverrides(overrides);
        }
      } catch {
        if (cancelled) return;
        setAvailabilityRules(null);
        setAvailabilityOverrides(null);
        setConflictsError((prev) => prev ?? strings.scheduleView.availabilityNotAvailable);
      }

      if (!cancelled) setConflictsLoading(false);
    })();
    return () => { cancelled = true; };
  }, [bootstrapped, showConflicts, siteId, weekStart, teamId, scopedEmployees]);


  // Apply WSV-2 filters (client-side, no mutating calls).
  const filteredView = useMemo(() => {
    return filterScheduleView({
      assignments,
      employees: scopedEmployees,
      templatesById,
      filters,
    });
  }, [assignments, scopedEmployees, templatesById, filters]);

  const visibleEmployees = filteredView.visibleEmployees;

  // Build assignment index by employee/date from FILTERED assignments.
  const assignmentsByEmpDay = useMemo(() => {
    const m = new Map<string, ScheduleAssignment[]>();
    for (const a of filteredView.assignments) {
      const key = `${a.employee_id === null ? "open" : a.employee_id}|${a.date}`;
      const arr = m.get(key) ?? [];
      arr.push(a);
      m.set(key, arr);
    }
    // stable by template then id
    for (const arr of m.values()) arr.sort((a, b) => a.shift_template_id - b.shift_template_id || a.id - b.id);
    return m;
  }, [filteredView.assignments]);

  const openAssignmentsByDay = useMemo(() => {
    const m = new Map<string, ScheduleAssignment[]>();
    for (const d of days) {
      m.set(d, (assignmentsByEmpDay.get(`open|${d}`) ?? []).filter((a) => a.employee_id === null));
    }
    return m;
  }, [assignmentsByEmpDay, days]);

  const hasAnyOpen = useMemo(
    () => filteredView.visibleOpenAssignments.length > 0,
    [filteredView.visibleOpenAssignments],
  );

  // Legend: templates that actually appear in the schedule (deterministic order).
  const blockIds = useMemo(() => {
    const ids = new Set<number>();
    for (const b of shiftBlocks) ids.add(b.id);
    for (const t of templates) if (typeof t.shift_block_id === "number") ids.add(t.shift_block_id);
    for (const d of demandRows) ids.add(d.shift_block_id);
    const arr = [...ids];
    arr.sort((a, b) => a - b);
    return arr;
  }, [shiftBlocks, templates, demandRows]);

  const blockNames = useMemo(() => {
    const m = new Map<number, string>();
    for (const b of shiftBlocks) m.set(b.id, b.name);
    return m;
  }, [shiftBlocks]);

  const solverDemand = useMemo(
    () => (schedule ? extractSolverDemandSnapshot(solverRuns, schedule.id) : null),
    [solverRuns, schedule],
  );

  const coverage = useMemo(
    () => computeCoverage({
      days,
      assignments,
      templatesById,
      shiftBlockIds: blockIds,
      demand: demandRows,
      solverDemand,
    }),
    [days, assignments, templatesById, blockIds, demandRows, solverDemand],
  );

  const coverageRows = useMemo(
    () => buildCoverageRows({ cells: coverage.cells, blockNames }),
    [coverage.cells, blockNames],
  );

  const conflicts = useMemo(() => {
    if (!showConflicts) return null;
    return deriveScheduleConflicts({
      assignments,
      timeOff: timeOffRequests,
      availabilityRules,
      availabilityOverrides,
      templatesById,
      visibleEmployeeIds: null,
    });
  }, [showConflicts, assignments, timeOffRequests, availabilityRules, availabilityOverrides, templatesById]);

  const legendTemplates = useMemo(() => {
    const seen = new Set<number>();
    const out: ShiftTemplateRef[] = [];
    for (const a of assignments) {
      if (seen.has(a.shift_template_id)) continue;
      seen.add(a.shift_template_id);
      const t = templatesById.get(a.shift_template_id);
      if (t) out.push(t);
      else out.push({ id: a.shift_template_id, name: `Template #${a.shift_template_id}` });
    }
    out.sort((a, b) => templateLabel(a).localeCompare(templateLabel(b)) || a.id - b.id);
    return out;
  }, [assignments, templatesById]);

  const statusOptions = [
    { value: "published", label: strings.scheduleView.statusPublished },
    { value: "draft", label: strings.scheduleView.statusDraft },
    { value: "archived", label: strings.scheduleView.statusArchived },
  ];

  const teamsById = useMemo(() => {
    const m = new Map<number, Opt>();
    for (const t of teams) m.set(Number(t.id), t);
    return m;
  }, [teams]);

  const employeesById = useMemo(() => {
    const m = new Map<number, EmployeeRef>();
    for (const e of scopedEmployees) m.set(e.id, e);
    // include any employee referenced by assignments even if out of scope (defensive)
    for (const e of employees) if (!m.has(e.id)) m.set(e.id, e);
    return m;
  }, [scopedEmployees, employees]);

  function handleExportCsv() {
    if (!schedule) return;
    const csv = buildScheduleViewCsv({
      context: {
        siteId: siteId || schedule.site_id,
        weekStart,
        scheduleId: schedule.id,
      },
      assignments: filteredView.assignments,
      employeesById,
      templatesById,
      rolesById,
      teamsById,
      blockNamesById: blockNames,
    });
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = scheduleViewCsvFilename(siteId || schedule.site_id, weekStart);
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  function handlePrint() {
    window.print();
  }

  const siteName = sites.find((s) => String(s.id) === String(siteId))?.name;

  function renderCell(as: ScheduleAssignment[], indicators: Array<{ kind: string; label: string; detail: string }> = []) {
    if (as.length === 0) return <span className="ls-sv-empty">—</span>;
    return (
      <div className="ls-sv-cellstack">
        {as.map((a) => {
          const t = templatesById.get(a.shift_template_id);
          const color = colorForTemplate(a.shift_template_id);
          const fg = contrastText(color);
          const label = t ? templateLabel(t) : `#${a.shift_template_id}`;
          const range = timeRange(t);
          const roleId = t?.required_skill_id ? null : null; // no direct role on template; role shown via employee/legend
          void roleId;
          return (
            <div
              key={a.id}
              className="ls-sv-shift"
              style={{ borderLeftColor: color, backgroundColor: `${color}1A` }}
              title={`${label}${range ? ` ${range}` : ""}`}
            >
              <span className="ls-sv-shift__dot" style={{ backgroundColor: color, color: fg }} aria-hidden="true" />
              <span className="ls-sv-shift__name">{label}</span>
              {range ? <span className="ls-sv-shift__time">{range}</span> : null}
            </div>
          );
        })}
        {indicators.length > 0 ? (
          <div className="ls-sv-indicators" aria-label={strings.scheduleView.conflictIndicators}>
            {indicators.map((ind, idx) => (
              <div
                key={`${ind.kind}-${idx}`}
                className={`ls-sv-indicator ls-sv-indicator--${ind.kind}`}
                title={ind.detail}
              >
                <span className="ls-sv-indicator__icon" aria-hidden="true">
                  {ind.kind === "time_off" ? "⛔" : ind.kind === "unavailable" ? "◌" : "⚠"}
                </span>
                <span className="ls-sv-indicator__label">{ind.label}</span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    );
  }

  // Determine if a role badge is available for an employee row.
  function roleBadgeForEmployee(e: EmployeeRef): string | null {
    const rid = employeeRoleId(e);
    if (rid == null) return null;
    const r = rolesById.get(Number(rid));
    return r ? (r.name || r.code || `Role #${rid}`) : `Role #${rid}`;
  }

  const activeFilterChips: Array<{ key: string; label: string; onRemove: () => void }> = [];
  if (filters.employeeId != null) {
    const emp = employees.find((e) => e.id === filters.employeeId);
    activeFilterChips.push({
      key: "employee_id",
      label: `${strings.scheduleView.filterEmployee}: ${emp ? employeeName(emp) : `#${filters.employeeId}`}`,
      onRemove: () => updateFilters({ employeeId: null }),
    });
  }
  if (filters.roleId != null) {
    const r = rolesById.get(filters.roleId);
    activeFilterChips.push({
      key: "role_id",
      label: `${strings.scheduleView.filterRole}: ${r ? (r.name || r.code || `#${filters.roleId}`) : `#${filters.roleId}`}`,
      onRemove: () => updateFilters({ roleId: null }),
    });
  }
  if (filters.shiftTemplateId != null) {
    const t = templatesById.get(filters.shiftTemplateId);
    activeFilterChips.push({
      key: "shift_template_id",
      label: `${strings.scheduleView.filterShift}: ${t ? templateLabel(t) : `#${filters.shiftTemplateId}`}`,
      onRemove: () => updateFilters({ shiftTemplateId: null }),
    });
  }
  if (filters.assignmentStatus !== "all") {
    const label =
      filters.assignmentStatus === "open"
        ? strings.scheduleView.assignmentStatusOpen
        : strings.scheduleView.assignmentStatusAssigned;
    activeFilterChips.push({
      key: "assignment_status",
      label: `${strings.scheduleView.filterAssignmentStatus}: ${label}`,
      onRemove: () => updateFilters({ assignmentStatus: "all" }),
    });
  }
  if (filters.query.trim()) {
    activeFilterChips.push({
      key: "q",
      label: `${strings.scheduleView.search}: ${filters.query.trim()}`,
      onRemove: () => {
        if (debounceRef.current) window.clearTimeout(debounceRef.current);
        setSearchDraft("");
        updateFilters({ query: "" });
      },
    });
  }

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={strings.scheduleView.title}
        description={strings.scheduleView.subtitle}
        actions={
          <div className="ls-sv-actions">
            {schedule ? (
              <Button variant="secondary" size="sm" onClick={handleExportCsv}>
                {strings.scheduleView.exportCsv}
              </Button>
            ) : null}
            <Button variant="secondary" size="sm" onClick={handlePrint}>
              {strings.scheduleView.print}
            </Button>
            {schedule ? (
              <Link className="ls-button ls-button--secondary" to={`/schedules/${schedule.id}`}>
                {strings.scheduleView.openSchedule}
              </Link>
            ) : null}
          </div>
        }
      />

      {error ? <Alert kind="error">{error}</Alert> : null}

      <section className="ls-panel">
        <div className="ls-sv-controls" aria-label={strings.scheduleView.title}>
          <div className="ls-field">
            <label className="ls-label" htmlFor="sv-site">{strings.scheduleView.site}</label>
            <select
              id="sv-site"
              className="ls-select"
              value={siteId}
              onChange={(e) => {
                updateParams({ site_id: e.target.value, team_id: "" });
              }}
            >
              <option value="">{strings.scheduleView.noSites}</option>
              {sites.map((s) => (
                <option key={s.id} value={String(s.id)}>{s.name || `Site #${s.id}`}</option>
              ))}
            </select>
          </div>

          <div className="ls-field">
            <label className="ls-label" htmlFor="sv-team">{strings.scheduleView.team}</label>
            <select
              id="sv-team"
              className="ls-select"
              value={teamId}
              onChange={(e) => updateParams({ team_id: e.target.value })}
            >
              <option value="">{strings.scheduleView.allTeams}</option>
              {filteredTeams.map((t) => (
                <option key={t.id} value={String(t.id)}>{t.name || `Team #${t.id}`}</option>
              ))}
            </select>
          </div>

          <div className="ls-field">
            <label className="ls-label" htmlFor="sv-status">{strings.scheduleView.status}</label>
            <select
              id="sv-status"
              className="ls-select"
              value={status}
              onChange={(e) => updateParams({ status: e.target.value })}
            >
              {statusOptions.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>

          <div className="ls-field">
            <label className="ls-label" htmlFor="sv-week">{strings.scheduleView.weekStart}</label>
            <input
              id="sv-week"
              className="ls-input"
              type="date"
              value={weekStart}
              onChange={(e) => updateParams({ week_start: e.target.value || todayMonday })}
            />
          </div>

          <div className="ls-sv-weeknav" aria-label={strings.scheduleView.weekLabel.replace("{week}", weekStart)}>
            <Button variant="secondary" size="sm" onClick={() => updateParams({ week_start: addDays(weekStart, -7) })}>
              {strings.scheduleView.prevWeek}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => updateParams({ week_start: todayMonday })}>
              {strings.scheduleView.thisWeek}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => updateParams({ week_start: addDays(weekStart, 7) })}>
              {strings.scheduleView.nextWeek}
            </Button>
          </div>
        </div>

        <div className="ls-sv-filters" aria-label={strings.scheduleView.filters}>
          <div className="ls-sv-filters__title">{strings.scheduleView.filters}</div>
          <div className="ls-sv-controls ls-sv-controls--filters">
            <div className="ls-field">
              <label className="ls-label" htmlFor="sv-filter-employee">{strings.scheduleView.filterEmployee}</label>
              <select
                id="sv-filter-employee"
                className="ls-select"
                value={filters.employeeId != null ? String(filters.employeeId) : ""}
                onChange={(e) => updateFilters({ employeeId: parsePositiveInt(e.target.value) })}
              >
                <option value="">{strings.scheduleView.allEmployees}</option>
                {scopedEmployees.map((e) => (
                  <option key={e.id} value={String(e.id)}>{employeeName(e)} (#{e.id})</option>
                ))}
              </select>
            </div>

            <div className="ls-field">
              <label className="ls-label" htmlFor="sv-filter-role">{strings.scheduleView.filterRole}</label>
              <select
                id="sv-filter-role"
                className="ls-select"
                value={filters.roleId != null ? String(filters.roleId) : ""}
                onChange={(e) => updateFilters({ roleId: parsePositiveInt(e.target.value) })}
              >
                <option value="">{strings.scheduleView.allRoles}</option>
                {roles.map((r) => (
                  <option key={r.id} value={String(r.id)}>{r.name || r.code || `Role #${r.id}`}</option>
                ))}
              </select>
            </div>

            <div className="ls-field">
              <label className="ls-label" htmlFor="sv-filter-shift">{strings.scheduleView.filterShift}</label>
              <select
                id="sv-filter-shift"
                className="ls-select"
                value={filters.shiftTemplateId != null ? String(filters.shiftTemplateId) : ""}
                onChange={(e) => updateFilters({ shiftTemplateId: parsePositiveInt(e.target.value) })}
              >
                <option value="">{strings.scheduleView.allShifts}</option>
                {templates.map((t) => (
                  <option key={t.id} value={String(t.id)}>{templateLabel(t)}</option>
                ))}
              </select>
            </div>

            <div className="ls-field">
              <label className="ls-label" htmlFor="sv-filter-assignment-status">{strings.scheduleView.filterAssignmentStatus}</label>
              <select
                id="sv-filter-assignment-status"
                className="ls-select"
                value={filters.assignmentStatus}
                onChange={(e) => updateFilters({ assignmentStatus: normalizeAssignmentStatus(e.target.value) })}
              >
                <option value="all">{strings.scheduleView.assignmentStatusAll}</option>
                <option value="assigned">{strings.scheduleView.assignmentStatusAssigned}</option>
                <option value="open">{strings.scheduleView.assignmentStatusOpen}</option>
              </select>
            </div>

            <div className="ls-field ls-sv-search">
              <label className="ls-label" htmlFor="sv-search">{strings.scheduleView.search}</label>
              <input
                id="sv-search"
                className="ls-input"
                type="search"
                value={searchDraft}
                placeholder={strings.scheduleView.searchPlaceholder}
                onChange={(e) => onSearchChange(e.target.value)}
              />
            </div>

            <div className="ls-sv-filter-actions">
              <Button variant="secondary" size="sm" onClick={clearFilters}>
                {strings.scheduleView.clearFilters}
              </Button>
            </div>
          </div>

          <div className="ls-sv-coverage-toggle">
            <label className="ls-checkbox-label" htmlFor="sv-show-coverage">
              <input
                id="sv-show-coverage"
                type="checkbox"
                checked={showCoverage}
                onChange={(e) => {
                  const next = new URLSearchParams(searchParamsRef.current);
                  const v = coverageToParam(e.target.checked);
                  if (v) next.set("show_coverage", v);
                  else next.delete("show_coverage");
                  if (!next.get("week_start")) next.set("week_start", todayMonday);
                  if (!next.get("status")) next.set("status", "published");
                  setSearchParams(next, { replace: true });
                }}
              />
              <span>{strings.scheduleView.showCoverage}</span>
            </label>
            <label className="ls-checkbox-label" htmlFor="sv-show-conflicts">
              <input
                id="sv-show-conflicts"
                type="checkbox"
                checked={showConflicts}
                onChange={(e) => {
                  const next = new URLSearchParams(searchParamsRef.current);
                  const v = conflictsToParam(e.target.checked);
                  if (v) next.set("show_conflicts", v);
                  else next.delete("show_conflicts");
                  if (!next.get("week_start")) next.set("week_start", todayMonday);
                  if (!next.get("status")) next.set("status", "published");
                  setSearchParams(next, { replace: true });
                }}
              />
              <span>{strings.scheduleView.showConflicts}</span>
            </label>
          </div>

          {activeFilterChips.length > 0 ? (
            <div className="ls-sv-chips" aria-label={strings.scheduleView.activeFilters}>
              <span className="ls-sv-chips__label">{strings.scheduleView.activeFilters}:</span>
              {activeFilterChips.map((chip) => (
                <button
                  key={chip.key}
                  type="button"
                  className="ls-sv-chip"
                  onClick={chip.onRemove}
                  aria-label={`${strings.scheduleView.removeFilter}: ${chip.label}`}
                  title={strings.scheduleView.removeFilter}
                >
                  <span>{chip.label}</span>
                  <span aria-hidden="true" className="ls-sv-chip__x">×</span>
                </button>
              ))}
            </div>
          ) : null}

          <div className="ls-sv-presets" aria-label={strings.scheduleView.presets}>
            <div className="ls-sv-filters__title">{strings.scheduleView.presets}</div>
            <div className="ls-sv-controls ls-sv-controls--presets">
              <div className="ls-field">
                <label className="ls-label" htmlFor="sv-preset-name">{strings.scheduleView.presetName}</label>
                <input
                  id="sv-preset-name"
                  className="ls-input"
                  type="text"
                  value={presetName}
                  placeholder={strings.scheduleView.presetNamePlaceholder}
                  onChange={(e) => setPresetName(e.target.value)}
                />
              </div>
              <div className="ls-sv-filter-actions">
                <Button variant="secondary" size="sm" onClick={saveCurrentPreset}>
                  {strings.scheduleView.savePreset}
                </Button>
              </div>
              <div className="ls-field">
                <label className="ls-label" htmlFor="sv-preset-select">{strings.scheduleView.presetSelect}</label>
                <select
                  id="sv-preset-select"
                  className="ls-select"
                  value={selectedPresetId}
                  onChange={(e) => setSelectedPresetId(e.target.value)}
                >
                  <option value="">{strings.scheduleView.presetNone}</option>
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>{p.name}</option>
                  ))}
                </select>
              </div>
              <div className="ls-sv-filter-actions">
                <Button variant="secondary" size="sm" onClick={applySelectedPreset} disabled={!selectedPresetId}>
                  {strings.scheduleView.applyPreset}
                </Button>
                <Button variant="secondary" size="sm" onClick={deleteSelectedPreset} disabled={!selectedPresetId}>
                  {strings.scheduleView.deletePreset}
                </Button>
              </div>
            </div>
            {presetError ? <Alert kind="warning">{presetError}</Alert> : null}
            {presetNotice ? <p className="ls-muted" role="status" aria-live="polite">{presetNotice}</p> : null}
          </div>
        </div>

        {showConflicts ? (
          <div className="ls-sv-conflicts-status" aria-live="polite">
            {conflictsLoading ? <span className="ls-muted">{strings.scheduleView.conflictsLoading}</span> : null}
            {conflictsError ? <Alert kind="warning">{conflictsError}</Alert> : null}
            {!conflictsLoading && conflicts?.availabilityStatus === "unavailable" ? (
              <div className="ls-sv-conflicts-note" role="status">
                <span aria-hidden="true">⚠ </span>
                <span>{strings.scheduleView.availabilityNotAvailable}</span>
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="ls-sv-meta" aria-live="polite">
          <span className="ls-sv-meta__item">
            <strong>{strings.scheduleView.weekLabel.replace("{week}", weekStart)}</strong>
          </span>
          {siteName ? <span className="ls-sv-meta__item">{siteName}</span> : null}
          {schedule ? (
            <span className="ls-sv-meta__item">
              <Badge tone={schedule.status === "published" ? "success" : schedule.status === "archived" ? "neutral" : "warning"}>
                {schedule.status}
              </Badge>{" "}
              <span>{strings.scheduleView.scheduleLabel
                .replace("{id}", String(schedule.id))
                .replace("{version}", String(schedule.version))
                .replace("{status}", schedule.status)}</span>
            </span>
          ) : null}
        </div>
        <div className="ls-sv-print-summary" aria-hidden="true">
          <span><strong>{strings.scheduleView.site}:</strong> {siteName || siteId || "—"}</span>
          <span><strong>{strings.scheduleView.weekStart}:</strong> {weekStart}</span>
          <span><strong>{strings.scheduleView.status}:</strong> {status}</span>
          <span>
            <strong>{strings.scheduleView.filters}:</strong>{" "}{activeFilterChips.length > 0 ? activeFilterChips.map((c) => c.label).join("; ") : strings.scheduleView.assignmentStatusAll}
          </span>
        </div>
      </section>

      {loading ? (
        <LoadingState label={strings.scheduleView.loading} />
      ) : !siteId ? (
        <EmptyState message={strings.scheduleView.noSites} />
      ) : !schedule ? (
        <div className="ls-empty" role="status">
          <p className="ls-empty__title">{strings.scheduleView.emptyTitle}</p>
          <p className="ls-empty__message">{strings.scheduleView.empty}</p>
        </div>
      ) : (
        <section className="ls-panel">
          <div className="ls-sv-legend" aria-label={strings.scheduleView.legend} tabIndex={0}>
            <span className="ls-sv-legend__title">{strings.scheduleView.legend}:</span>
            <span className="ls-sv-legend__item">
              <span className="ls-sv-shift__dot ls-sv-shift__dot--open" aria-hidden="true" />
              {strings.scheduleView.legendOpen}
            </span>
            {legendTemplates.map((t) => {
              const color = colorForTemplate(t.id);
              return (
                <span key={t.id} className="ls-sv-legend__item">
                  <span className="ls-sv-shift__dot" style={{ backgroundColor: color }} aria-hidden="true" />
                  <span>{templateLabel(t)}</span>
                  {timeRange(t) ? <span className="ls-sv-legend__time">({timeRange(t)})</span> : null}
                </span>
              );
            })}
          </div>

          <div className="ls-table-wrap" tabIndex={0} aria-label={strings.scheduleView.title}>
            <table className="ls-table ls-sv-table">
              <thead>
                <tr>
                  <th scope="col" className="ls-sv-stickycol">{strings.scheduleView.colEmployee}</th>
                  {days.map((d) => (
                    <th scope="col" key={d}>
                      <div className="ls-sv-dayhead">
                        <span>{dayLabel(d)}</span>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleEmployees.map((emp) => {
                  const roleLabel = roleBadgeForEmployee(emp);
                  return (
                    <tr key={emp.id}>
                      <th scope="row" className="ls-sv-stickycol ls-sv-emp">
                        <div className="ls-sv-emp__name">{employeeName(emp)}</div>
                        <div className="ls-sv-emp__meta">
                          <span className="ls-sv-emp__id">#{emp.id}</span>
                          {roleLabel ? <span className="ls-sv-role">{roleLabel}</span> : null}
                        </div>
                      </th>
                      {days.map((d) => {
                        const as = (assignmentsByEmpDay.get(`${emp.id}|${d}`) ?? []).filter((a) => a.employee_id !== null);
                        const indicators = showConflicts && conflicts ? (conflicts.byCell.get(`${emp.id}|${d}`) ?? []) : [];
                        return (
                          <td key={d} className="ls-sv-cell">
                            {renderCell(as, indicators)}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}

                {hasAnyOpen ? (
                  <tr className="ls-sv-openrow">
                    <th scope="row" className="ls-sv-stickycol ls-sv-emp ls-sv-emp--open">
                      <div className="ls-sv-emp__name">{strings.scheduleView.openShifts}</div>
                      <div className="ls-sv-emp__meta">
                        <span className="ls-sv-role ls-sv-role--open">{strings.scheduleView.legendOpen}</span>
                      </div>
                    </th>
                    {days.map((d) => {
                      const as = openAssignmentsByDay.get(d) ?? [];
                      return (
                        <td key={d} className="ls-sv-cell ls-sv-cell--open">
                          {renderCell(as)}
                        </td>
                      );
                    })}
                  </tr>
                ) : null}

                {visibleEmployees.length === 0 && !hasAnyOpen ? (
                  <tr>
                    <td colSpan={8} className="ls-sv-emptyrow">
                      {hasActiveFilters(filters) ? strings.scheduleView.noFilterResults : strings.scheduleView.noAssignments}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          {showCoverage ? (
            <div className="ls-sv-coverage" aria-label={strings.scheduleView.coverageTitle}>
              <div className="ls-sv-coverage__header">
                <h3 className="ls-sv-coverage__title">{strings.scheduleView.coverageTitle}</h3>
                <span className="ls-sv-coverage__source">
                  {strings.scheduleView.coverageSource}:{" "}
                  <strong>
                    {coverage.source === "solver"
                      ? strings.scheduleView.coverageSourceSolver
                      : coverage.source === "demand"
                        ? strings.scheduleView.coverageSourceDemand
                        : strings.scheduleView.coverageSourceNone}
                  </strong>
                </span>
              </div>
              {coverageError ? <Alert kind="warning">{coverageError}</Alert> : null}
              {coverageLoading ? (
                <p className="ls-muted">{strings.scheduleView.loading}</p>
              ) : coverageRows.length === 0 ? (
                <p className="ls-muted">{strings.scheduleView.coverageNoBlocks}</p>
              ) : (
                <div className="ls-table-wrap">
                  <table className="ls-table ls-sv-coverage-table">
                    <thead>
                      <tr>
                        <th scope="col">{strings.scheduleView.coverageDay}</th>
                        <th scope="col">{strings.scheduleView.coverageShiftBlock}</th>
                        <th scope="col">{strings.scheduleView.coverageAssigned}</th>
                        <th scope="col">{strings.scheduleView.coverageRequired}</th>
                        <th scope="col">{strings.scheduleView.coverageShortfall}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {coverageRows.map((row) => (
                        <tr key={row.key} className={row.status === "shortfall" ? "ls-sv-coverage-row--shortfall" : undefined}>
                          <td>{shortDay(row.date)} <span className="ls-muted">{row.date}</span></td>
                          <td>{row.blockName}</td>
                          <td>{row.assigned}</td>
                          <td>
                            {row.required === null ? (
                              <span className="ls-sv-coverage-neutral">{strings.scheduleView.coverageNoTarget}</span>
                            ) : (
                              row.required
                            )}
                          </td>
                          <td>
                            {row.status === "no_target" ? (
                              <span className="ls-sv-coverage-neutral">{strings.scheduleView.coverageNoTarget}</span>
                            ) : row.status === "shortfall" ? (
                              <span className="ls-sv-coverage-shortfall">
                                <span aria-hidden="true" className="ls-sv-coverage-shortfall__icon">⚠</span>
                                <span>{strings.scheduleView.coverageShort.replace("{count}", String(row.shortfall ?? 0))}</span>
                              </span>
                            ) : (
                              <span className="ls-sv-coverage-ok">{strings.scheduleView.coverageOk}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : null}
        </section>
      )}
    </div>
  );
}
