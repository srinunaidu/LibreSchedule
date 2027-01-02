// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { demandApi, type DemandRow } from "../api/demand";
import { useAuth } from "../auth/AuthProvider";
import { orgApi } from "../api/org";
import { schedulesApi, type Schedule, type ScheduleAssignment, type SolverRun, type TimeOffRequest } from "../api/schedules";
import { settingsApi } from "../api/settings";
import { workforceApi } from "../api/workforce";
import { Alert } from "../components/Alert";
import { LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button } from "../components/ui";
import { strings, t } from "../i18n/strings";
import {
  buildAssignmentIndex,
  cellKey,
  computeCoverage,
  computeWarnings,
  dayLabel,
  diffAssignments,
  employeeName,
  isoAddDays,
  shortDay,
  summarizeAssignments,
  templateLabel,
  weekDays,
  type AssignmentDiff,
  type DemandRef,
  type EmployeeRef,
  type ShiftTemplateRef,
  type WarningItem,
} from "./scheduleEditorUtils";

type UndoAction =
  | { kind: "create"; created: ScheduleAssignment }
  | { kind: "delete"; deleted: ScheduleAssignment }
  | { kind: "update"; before: ScheduleAssignment; after: ScheduleAssignment };

type CellTarget = { employeeId: number | null; date: string; assignment?: ScheduleAssignment };

function asNum(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function errCode(e: unknown): string | undefined {
  if (!e || typeof e !== "object") return undefined;
  const r = e as Record<string, unknown>;
  return typeof r.code === "string" ? r.code : undefined;
}

function errDetail(e: unknown, fallback: string): string {
  if (!e || typeof e !== "object") return fallback;
  const r = e as Record<string, unknown>;
  return (typeof r.detail === "string" && r.detail) || fallback;
}

function isConflict(e: unknown): boolean {
  const code = errCode(e);
  return code === "schedule_version_conflict" || code === "invalid_transition" || code === "conflict";
}

export function ScheduleDetailPage() {
  const { scheduleId } = useParams();
  const id = Number(scheduleId);
  const navigate = useNavigate();
  const { user } = useAuth();
  const role = user?.role_code ?? "";
  const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), []);
  const canUseAdvancedEditor = user?.role_code === "admin" || user?.role_code === "manager";
  function isPastDate(day: string): boolean {
    return day < todayIso;
  }
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [assignments, setAssignments] = useState<ScheduleAssignment[]>([]);
  const [employees, setEmployees] = useState<EmployeeRef[]>([]);
  const [teams, setTeams] = useState<Array<{ id: number; name: string }>>([]);
  const [shiftTemplates, setShiftTemplates] = useState<ShiftTemplateRef[]>([]);
  const [shiftBlocks, setShiftBlocks] = useState<Array<{ id: number; name: string }>>([]);
  const [demand, setDemand] = useState<DemandRef[]>([]);
  const [solverRuns, setSolverRuns] = useState<SolverRun[]>([]);

  const [solverActionBusy, setSolverActionBusy] = useState<string | null>(null);
  const [solverActionMsg, setSolverActionMsg] = useState<string | null>(null);
  const [solverActionErr, setSolverActionErr] = useState<string | null>(null);
  const [whatIfLabel, setWhatIfLabel] = useState("What-if scenario");

  async function runSolverAction(action: "generate" | "re-solve" | "what-if") {
    if (!schedule) return;
    setSolverActionErr(null);
    setSolverActionMsg(null);
    setSolverActionBusy(action);
    try {
      const body = { demand_source: "forecast" as const };
      const res = action === "generate"
        ? await schedulesApi.generate(schedule.id, body)
        : action === "re-solve"
          ? await schedulesApi.reSolve(schedule.id, body)
          : await schedulesApi.whatIf(schedule.id, { ...body, label: whatIfLabel || "What-if scenario" });
      if (!res.ok) {
        const err = res.error as { detail?: string; title?: string } | undefined;
        setSolverActionErr(err?.detail ?? err?.title ?? `Failed to ${action}`);
        return;
      }
      const data = res.data as { solver_run?: { id?: number }; job_id?: number };
      const run = data.solver_run;
      const jobId = data.job_id;
      const suffix = action === "what-if" ? " (what-if, no assignments mutated)" : "";
      setSolverActionMsg(`${action} queued (run #${run?.id ?? "?"}, job #${jobId ?? "?"})${suffix}`);
      await load();
    } finally {
      setSolverActionBusy(null);
    }
  }
  const [timeOff, setTimeOff] = useState<TimeOffRequest[]>([]);
  const [constraints, setConstraints] = useState<Record<string, unknown> | null>(null);
  const [solverDefaults, setSolverDefaults] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);

  // filters
  const [teamFilter, setTeamFilter] = useState<string>("");
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [blockFilter, setBlockFilter] = useState<string>("");

  // editor panel
  const [editing, setEditing] = useState<CellTarget | null>(null);
  const [editTemplateId, setEditTemplateId] = useState<string>("");
  const [editLocked, setEditLocked] = useState(false);
  const [editOpenShift, setEditOpenShift] = useState(false);
  const [panelError, setPanelError] = useState<string | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const lastFocusRef = useRef<HTMLElement | null>(null);

  // undo/redo
  const [undoStack, setUndoStack] = useState<UndoAction[]>([]);
  const [redoStack, setRedoStack] = useState<UndoAction[]>([]);

  // publish dialog
  const [publishOpen, setPublishOpen] = useState(false);
  const [publishCompare, setPublishCompare] = useState<AssignmentDiff | null>(null);
  const [publishCompareLoading, setPublishCompareLoading] = useState(false);
  const [publishNoPrevious, setPublishNoPrevious] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [approvalDialog, setApprovalDialog] = useState<"submit" | "approve" | "reject" | null>(null);
  const [approvalNote, setApprovalNote] = useState("");
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [approvalBusy, setApprovalBusy] = useState(false);

  // virtualization
  const [rowWindowStart, setRowWindowStart] = useState(0);
  const ROW_WINDOW = 60;

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    const [s, a] = await Promise.all([schedulesApi.get(id), schedulesApi.listAssignments(id)]);
    if (!s.ok) {
      setError(s.error.detail ?? strings.schedules.loadError);
      setLoading(false);
      return;
    }
    setSchedule(s.data);
    if (a.ok) setAssignments(a.data.items);
    else setError(a.error.detail ?? strings.schedules.loadError);

    // reference data (best effort)
    const [empRes, tplRes, teamsRes, blocksRes, settingsRes, solverRes, toffRes] = await Promise.all([
      workforceApi.listEmployees({ page: 1, page_size: 200, site_id: s.data.site_id }),
      orgApi.list("shift-templates", { page: 1, page_size: 200, site_id: s.data.site_id }),
      orgApi.list("teams", { page: 1, page_size: 200, site_id: s.data.site_id }),
      orgApi.list("shift-blocks", { page: 1, page_size: 200, site_id: s.data.site_id }),
      settingsApi.list(),
      schedulesApi.listSolverRuns({ schedule_id: s.data.id }),
      schedulesApi.listTimeOffRequests({ status: "approved", page: 1, page_size: 200 }),
    ]);
    if (empRes.ok) setEmployees((empRes.data.items ?? []) as EmployeeRef[]);
    if (tplRes.ok) setShiftTemplates((tplRes.data.items ?? []) as ShiftTemplateRef[]);
    if (teamsRes.ok) setTeams(((teamsRes.data.items ?? []) as Array<Record<string, unknown>>).map((r) => ({ id: Number(r.id), name: String(r.name ?? r.code ?? r.id) })));
    if (blocksRes.ok) setShiftBlocks(((blocksRes.data.items ?? []) as Array<Record<string, unknown>>).map((r) => ({ id: Number(r.id), name: String(r.name ?? r.code ?? r.id) })));
    if (settingsRes.ok) {
      const items = settingsRes.data.items ?? [];
      const c = items.find((it) => it.key === "schedule.constraints");
      const sd = items.find((it) => it.key === "solver.defaults");
      setConstraints((c?.value as Record<string, unknown>) ?? null);
      setSolverDefaults((sd?.value as Record<string, unknown>) ?? null);
    }
    if (solverRes.ok) setSolverRuns(solverRes.data.items ?? []);
    if (toffRes.ok) setTimeOff(((toffRes.data as { items?: TimeOffRequest[] }).items ?? []) as TimeOffRequest[]);

    // demand for site/week
    const demRes = await demandApi.list({ site_id: s.data.site_id, page: 1, page_size: 500 });
    if (demRes.ok) {
      const weekStart = s.data.week_start;
      const weekEnd = isoAddDays(weekStart, 6);
      const rows = ((demRes.data.items ?? []) as DemandRow[]).filter((r) => r.date >= weekStart && r.date <= weekEnd);
      setDemand(rows.map((r) => ({ date: r.date, team_id: r.team_id, shift_block_id: r.shift_block_id, required_headcount: r.required_headcount, job_role_id: r.job_role_id })));
    }
    setLoading(false);
  }, [id]);

  useEffect(() => { void load(); }, [load]);

  const isDraft = schedule?.status === "draft";
  const isPending = schedule?.status === "pending_approval";
  const days = useMemo(() => (schedule ? weekDays(schedule.week_start) : []), [schedule]);
  const templatesById = useMemo(() => new Map(shiftTemplates.map((t) => [t.id, t])), [shiftTemplates]);
  const employeeIds = useMemo(() => new Set(employees.map((e) => e.id)), [employees]);

  const filteredEmployees = useMemo(() => {
    return employees.filter((e) => {
      if (teamFilter && String(e.team_id ?? "") !== teamFilter) return false;
      const roleId = e.role_id ?? e.job_role_id;
      if (roleFilter && String(roleId ?? "") !== roleFilter) return false;
      // active only by default
      if (e.active === false || e.status === "archived" || e.status === "inactive") return false;
      return true;
    });
  }, [employees, teamFilter, roleFilter]);

  const visibleEmployees = useMemo(() => filteredEmployees.slice(rowWindowStart, rowWindowStart + ROW_WINDOW), [filteredEmployees, rowWindowStart]);

  const roles = useMemo(() => {
    const m = new Map<number, string>();
    for (const e of employees) {
      const rid = e.role_id ?? e.job_role_id;
      if (typeof rid === "number") m.set(rid, `Role #${rid}`);
    }
    return [...m.entries()].map(([rid, name]) => ({ id: rid, name }));
  }, [employees]);

  const assignmentIndex = useMemo(() => buildAssignmentIndex(assignments), [assignments]);

  // coverage
  const blockIds = useMemo(() => {
    const ids = new Set<number>();
    for (const b of shiftBlocks) ids.add(b.id);
    for (const t of shiftTemplates) if (typeof t.shift_block_id === "number") ids.add(t.shift_block_id);
    for (const d of demand) ids.add(d.shift_block_id);
    const arr = [...ids];
    arr.sort((a, b) => a - b);
    return arr;
  }, [shiftBlocks, shiftTemplates, demand]);

  const solverDemand = useMemo((): DemandRef[] | null => {
    // pick latest successful/complete solver run for this schedule that has demand snapshot in result/stats
    const candidates = solverRuns.filter((r) => r.schedule_id === id);
    for (const r of candidates) {
      const stats = (r.stats ?? r.result ?? null) as Record<string, unknown> | null;
      const snap = stats?.demand_snapshot ?? stats?.demand ?? stats?.required;
      if (Array.isArray(snap)) {
        const rows: DemandRef[] = [];
        for (const it of snap as Array<Record<string, unknown>>) {
          const date = String(it.date ?? "");
          const team_id = asNum(it.team_id);
          const shift_block_id = asNum(it.shift_block_id);
          const required_headcount = asNum(it.required_headcount ?? it.required ?? it.count);
          if (date && team_id !== null && shift_block_id !== null && required_headcount !== null) {
            rows.push({ date, team_id, shift_block_id, required_headcount });
          }
        }
        if (rows.length > 0) return rows;
      }
    }
    return null;
  }, [solverRuns, id]);

  const coverage = useMemo(() => computeCoverage({ days, assignments, templatesById, shiftBlockIds: blockIds, demand, solverDemand }), [days, assignments, templatesById, blockIds, demand, solverDemand]);


  // warnings
  const approvedTimeOff = useMemo(() => timeOff.filter((t) => t.status === "approved"), [timeOff]);
  const maxHoursPerWeek = asNum(constraints?.max_hours_per_week ?? constraints?.max_weekly_hours ?? null);
  const maxConsecutiveDays = asNum(constraints?.max_consecutive_days ?? null);
  const warnings: WarningItem[] = useMemo(() => computeWarnings({
    assignments,
    days,
    templatesById,
    employeeIds,
    approvedTimeOff,
    maxHoursPerWeek,
    maxConsecutiveDays,
  }), [assignments, days, templatesById, employeeIds, approvedTimeOff, maxHoursPerWeek, maxConsecutiveDays]);

  const summary = useMemo(() => summarizeAssignments(assignments, templatesById), [assignments, templatesById]);

  function pushUndo(action: UndoAction) {
    setUndoStack((s) => [...s.slice(-99), action]);
    setRedoStack([]);
  }

  async function applyUndoAction(action: UndoAction, direction: "undo" | "redo") {
    // direction undo means revert action; redo means reapply
    setSaving(true);
    setPanelError(null);
    try {
      if (action.kind === "create") {
        if (direction === "undo") {
          const res = await schedulesApi.removeAssignment(id, action.created.id);
          if (!res.ok) throw res.error;
          setAssignments((prev) => prev.filter((a) => a.id !== action.created.id));
        } else {
          const res = await schedulesApi.addAssignment(id, { employee_id: action.created.employee_id, shift_template_id: action.created.shift_template_id, date: action.created.date, locked: action.created.locked, source: action.created.source });
          if (!res.ok) throw res.error;
          setAssignments((prev) => [...prev.filter((a) => a.id !== action.created.id), res.data]);
          // update stored action id
          action.created = res.data;
        }
      } else if (action.kind === "delete") {
        if (direction === "undo") {
          const res = await schedulesApi.addAssignment(id, { employee_id: action.deleted.employee_id, shift_template_id: action.deleted.shift_template_id, date: action.deleted.date, locked: action.deleted.locked, source: action.deleted.source });
          if (!res.ok) throw res.error;
          setAssignments((prev) => [...prev, res.data]);
          action.deleted = res.data;
        } else {
          const res = await schedulesApi.removeAssignment(id, action.deleted.id);
          if (!res.ok) throw res.error;
          setAssignments((prev) => prev.filter((a) => a.id !== action.deleted.id));
        }
      } else if (action.kind === "update") {
        const target = direction === "undo" ? action.before : action.after;
        const res = await schedulesApi.updateAssignment(id, (direction === "undo" ? action.after.id : action.before.id), {
          employee_id: target.employee_id,
          shift_template_id: target.shift_template_id,
          date: target.date,
          locked: target.locked,
          source: target.source,
        });
        if (!res.ok) throw res.error;
        setAssignments((prev) => prev.map((a) => (a.id === res.data.id ? res.data : a)));
        // sync ids
        if (direction === "undo") action.before = res.data; else action.after = res.data;
      }
      setToast(strings.schedules.saved);
    } catch (e) {
      handleMutationError(e);
    } finally {
      setSaving(false);
    }
  }

  function handleMutationError(e: unknown) {
    if (isConflict(e)) {
      setConflict(true);
      setToast(strings.schedules.conflictReload);
      // rollback handled by caller using previous state; clear redo/undo only on explicit reload
    } else {
      setToast(strings.schedules.saveError);
    }
    setError(errDetail(e, strings.schedules.saveError));
  }

  async function undo() {
    if (saving || undoStack.length === 0) return;
    const action = undoStack[undoStack.length - 1];
    setUndoStack((s) => s.slice(0, -1));
    await applyUndoAction(action, "undo");
    setRedoStack((s) => [...s, action]);
  }

  async function redo() {
    if (saving || redoStack.length === 0) return;
    const action = redoStack[redoStack.length - 1];
    setRedoStack((s) => s.slice(0, -1));
    await applyUndoAction(action, "redo");
    setUndoStack((s) => [...s, action]);
  }

  const undoRef = useRef(undo);
  const redoRef = useRef(redo);
  undoRef.current = undo;
  redoRef.current = redo;
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const mod = e.metaKey || e.ctrlKey;
      if (!mod) return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey) { e.preventDefault(); void undoRef.current(); }
      else if (key === "z" && e.shiftKey) { e.preventDefault(); void redoRef.current(); }
      else if (key === "y") { e.preventDefault(); void redoRef.current(); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function openEditor(target: CellTarget, anchor: HTMLElement) {
    if (!isDraft || isPastDate(target.date)) return;
    lastFocusRef.current = anchor;
    setEditing(target);
    setEditTemplateId(target.assignment ? String(target.assignment.shift_template_id) : "");
    setEditLocked(target.assignment?.locked ?? false);
    setEditOpenShift(target.assignment?.employee_id === null);
    setPanelError(null);
    setTimeout(() => panelRef.current?.querySelector<HTMLElement>("select,button,input")?.focus(), 0);
  }

  function closeEditor() {
    setEditing(null);
    setPanelError(null);
    lastFocusRef.current?.focus();
  }

  async function saveEditor() {
    if (!editing || !schedule) return;
    const templateId = Number(editTemplateId);
    if (!Number.isFinite(templateId) || templateId <= 0) {
      setPanelError(strings.schedules.addAssignmentError);
      return;
    }
    setSaving(true);
    setPanelError(null);
    const prevAssignments = assignments;
    try {
      if (editing.assignment) {
        const before = editing.assignment;
        const body = {
          employee_id: editOpenShift ? null : (before.employee_id ?? editing.employeeId),
          shift_template_id: templateId,
          date: before.date,
          locked: editLocked,
          source: before.source || "manual",
        };
        const res = await schedulesApi.updateAssignment(id, before.id, body);
        if (!res.ok) throw res.error;
        setAssignments((prev) => prev.map((a) => (a.id === before.id ? res.data : a)));
        pushUndo({ kind: "update", before, after: res.data });
      } else {
        const body = {
          employee_id: editOpenShift ? null : editing.employeeId,
          shift_template_id: templateId,
          date: editing.date,
          locked: editLocked,
          source: "manual",
        };
        const res = await schedulesApi.addAssignment(id, body);
        if (!res.ok) throw res.error;
        setAssignments((prev) => [...prev, res.data]);
        pushUndo({ kind: "create", created: res.data });
      }
      setToast(strings.schedules.saved);
      setEditing(null);
      lastFocusRef.current?.focus();
    } catch (e) {
      setAssignments(prevAssignments);
      if (isConflict(e)) { setConflict(true); setToast(strings.schedules.conflictReload); }
      else { setToast(strings.schedules.saveError); }
      setPanelError(errDetail(e, strings.schedules.saveError));
    } finally {
      setSaving(false);
    }
  }

  async function clearEditingAssignment() {
    if (!editing?.assignment) { closeEditor(); return; }
    const target = editing.assignment;
    setSaving(true);
    setPanelError(null);
    const prevAssignments = assignments;
    setAssignments((prev) => prev.filter((a) => a.id !== target.id));
    try {
      const res = await schedulesApi.removeAssignment(id, target.id);
      if (!res.ok) throw res.error;
      pushUndo({ kind: "delete", deleted: target });
      setToast(strings.schedules.saved);
      setEditing(null);
      lastFocusRef.current?.focus();
    } catch (e) {
      setAssignments(prevAssignments);
      if (isConflict(e)) { setConflict(true); setToast(strings.schedules.conflictReload); }
      else { setToast(strings.schedules.saveError); }
      setPanelError(errDetail(e, strings.schedules.saveError));
    } finally {
      setSaving(false);
    }
  }

  async function toggleLock(a: ScheduleAssignment) {
    if (!isDraft || saving || isPastDate(a.date)) return;
    const before = a;
    const afterLocked = !a.locked;
    const prevAssignments = assignments;
    setAssignments((prev) => prev.map((x) => (x.id === a.id ? { ...x, locked: afterLocked } : x)));
    setSaving(true);
    try {
      const res = await schedulesApi.updateAssignment(id, a.id, { locked: afterLocked });
      if (!res.ok) throw res.error;
      setAssignments((prev) => prev.map((x) => (x.id === a.id ? res.data : x)));
      pushUndo({ kind: "update", before, after: res.data });
      setToast(strings.schedules.saved);
    } catch (e) {
      setAssignments(prevAssignments);
      if (isConflict(e)) { setConflict(true); setToast(strings.schedules.conflictReload); }
      else { setToast(strings.schedules.saveError); }
      setError(errDetail(e, strings.schedules.saveError));
    } finally {
      setSaving(false);
    }
  }

  async function openPublishDialog() {
    if (!schedule) return;
    setPublishError(null);
    setPublishCompare(null);
    setPublishNoPrevious(false);
    setPublishOpen(true);
    setPublishCompareLoading(true);
    try {
      const listRes = await schedulesApi.list({ site_id: schedule.site_id, week_start: schedule.week_start, status: "published" });
      if (listRes.ok) {
        const prev = listRes.data.items.find((s) => s.id !== schedule.id);
        if (!prev) { setPublishNoPrevious(true); }
        else {
          const prevA = await schedulesApi.listAssignments(prev.id);
          if (prevA.ok) setPublishCompare(diffAssignments(prevA.data.items, assignments));
          else setPublishNoPrevious(true);
        }
      } else {
        setPublishNoPrevious(true);
      }
    } finally {
      setPublishCompareLoading(false);
    }
  }

  async function confirmPublish() {
    if (!schedule) return;
    setPublishing(true);
    setPublishError(null);
    const res = await schedulesApi.publish(id);
    setPublishing(false);
    if (res.ok) {
      setSchedule(res.data);
      setPublishOpen(false);
      setToast(strings.schedules.publishNotifyNote);
      await load();
    } else {
      setPublishError(errDetail(res.error, strings.schedules.publishError));
    }
  }

  async function submitApprovalDecision() {
    if (!schedule || !approvalDialog) return;
    setApprovalBusy(true);
    setApprovalError(null);
    try {
      const note = approvalNote.trim() || null;
      const res =
        approvalDialog === "submit"
          ? await schedulesApi.submitApproval(schedule.id, note)
          : approvalDialog === "approve"
            ? await schedulesApi.approve(schedule.id, note)
            : await schedulesApi.rejectApproval(schedule.id, note);
      if (!res.ok) {
        setApprovalError(res.error.detail || strings.schedules.approvalError);
        return;
      }
      setSchedule(res.data);
      setApprovalDialog(null);
      setApprovalNote("");
      setToast(
        approvalDialog === "submit"
          ? strings.schedules.approvalSubmitted
          : approvalDialog === "approve"
            ? strings.schedules.approvalApproved
            : strings.schedules.approvalRejected,
      );
      await load();
    } finally {
      setApprovalBusy(false);
    }
  }

  async function doNewVersion() {
    setError(null);
    const res = await schedulesApi.newVersion(id);
    if (res.ok) navigate(`/schedules/${res.data.id}`);
    else setError(errDetail(res.error, strings.schedules.newVersionError));
  }

  function focusCell(rowIndex: number, colIndex: number) {
    const el = document.querySelector<HTMLElement>(`[data-cell-row="${rowIndex}"][data-cell-col="${colIndex}"]`);
    el?.focus();
  }

  function onCellKeyDown(e: React.KeyboardEvent, rowIndex: number, colIndex: number, target: CellTarget) {
    if (e.key === "ArrowRight") { e.preventDefault(); focusCell(rowIndex, Math.min(6, colIndex + 1)); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); focusCell(rowIndex, Math.max(0, colIndex - 1)); }
    else if (e.key === "ArrowDown") { e.preventDefault(); focusCell(Math.min(visibleEmployees.length, rowIndex + 1), colIndex); }
    else if (e.key === "ArrowUp") { e.preventDefault(); focusCell(Math.max(0, rowIndex - 1), colIndex); }
    else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openEditor(target, e.currentTarget as HTMLElement);
    }
  }

  const hardViolations = warnings.filter((w) => w.kind === "duplicate_employee_day" || w.kind === "out_of_week" || w.kind === "invalid_ref" || w.kind === "time_off_conflict" || w.kind === "max_hours" || w.kind === "max_consecutive_days");
  const hasHardViolations = hardViolations.length > 0;
  const openShiftCount = summary.openShifts;
  const shortfallCells = coverage.cells.filter((c) => c.required !== null && c.assigned < c.required);
  const hasOverMax = warnings.some((w) => w.kind === "max_hours");
  const hasConflicts = warnings.some((w) => w.kind === "time_off_conflict" || w.kind === "duplicate_employee_day");

  const description = schedule
    ? t(strings.schedules.detailSummary, { site: schedule.site_id, week: schedule.week_start, version: schedule.version, status: schedule.status })
    : "";

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={t(strings.schedules.detailTitle, { id })}
        description={description}
        actions={
          canUseAdvancedEditor && schedule ? (
            <Link className="ls-button ls-button--secondary" to={`/schedules/${id}/editor`}>
              {strings.schedules.advancedEditor}
            </Link>
          ) : undefined
        }
      />

      {error ? <Alert kind="error">{error}</Alert> : null}
      {toast ? (
        <div className="ls-alert" role="status" aria-live="polite">
          <span>{toast}</span>
          {conflict ? (
            <Button size="sm" variant="secondary" onClick={() => { setConflict(false); setUndoStack([]); setRedoStack([]); void load(); }}>
              {strings.schedules.reload}
            </Button>
          ) : null}
        </div>
      ) : null}

      {loading && !schedule ? (
        <LoadingState label={strings.schedules.loadingEditor} />
      ) : !schedule ? null : (
        <>
          <section className="ls-panel">
            <div className="ls-panel__header">
              <div>
                <h3 className="ls-panel__title">{strings.schedules.detail}</h3>
                <p className="ls-muted">{t(strings.schedules.weekOf, { week: schedule.week_start })}</p>
              </div>
              <Badge tone={schedule.status === "published" ? "success" : schedule.status === "archived" ? "neutral" : "warning"}>
                {schedule.status}
              </Badge>
            </div>
            <div className="ls-flex-row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              {isDraft && role === "admin" ? <Button onClick={() => void openPublishDialog()}>{strings.schedules.publish}</Button> : null}
              {isDraft && role === "manager" ? (
                <Button onClick={() => { setApprovalNote(""); setApprovalError(null); setApprovalDialog("submit"); }}>
                  {strings.schedules.submitForApproval}
                </Button>
              ) : null}
              {isPending && role === "admin" ? (
                <>
                  <Button onClick={() => { setApprovalNote(""); setApprovalError(null); setApprovalDialog("approve"); }}>
                    {strings.schedules.approveSchedule}
                  </Button>
                  <Button variant="danger" onClick={() => { setApprovalNote(""); setApprovalError(null); setApprovalDialog("reject"); }}>
                    {strings.schedules.rejectSchedule}
                  </Button>
                </>
              ) : null}
              {isDraft ? <Button variant="secondary" onClick={() => void undo()} disabled={saving || undoStack.length === 0}>{strings.schedules.undo}</Button> : null}
              {isDraft ? <Button variant="secondary" onClick={() => void redo()} disabled={saving || redoStack.length === 0}>{strings.schedules.redo}</Button> : null}
              {schedule.status === "published" ? <Button variant="secondary" onClick={() => void doNewVersion()}>{strings.schedules.newVersion}</Button> : null}
              {schedule.status === "published" ? <span className="ls-muted">{strings.schedules.publishedReadonly}</span> : null}
              {schedule.status === "archived" ? <span className="ls-muted">{strings.schedules.publishedReadonly}</span> : null}
              {isPending ? <span className="ls-muted">{strings.schedules.pendingApprovalNotice}</span> : null}
              {schedule.approval_note ? (
                <span className="ls-muted">{t(strings.schedules.approvalNoteShown, { note: schedule.approval_note })}</span>
              ) : null}
              <span className="ls-muted" aria-live="polite">{saving ? strings.schedules.saving : strings.schedules.saved}</span>
            </div>
          </section>

          <section className="ls-panel">
            <div className="ls-panel__header">
              <h3 className="ls-panel__title">{strings.schedules.gridTitle}</h3>
              <div className="ls-flex-row" style={{ gap: 8, flexWrap: "wrap" }}>
                <label className="ls-field ls-field--narrow">
                  <span className="ls-label">{strings.schedules.filterTeam}</span>
                  <select className="ls-select" aria-label={strings.schedules.filterTeam} value={teamFilter} onChange={(e) => setTeamFilter(e.target.value)}>
                    <option value="">{strings.schedules.allTeams}</option>
                    {teams.map((tm) => <option key={tm.id} value={String(tm.id)}>{tm.name}</option>)}
                  </select>
                </label>
                <label className="ls-field ls-field--narrow">
                  <span className="ls-label">{strings.schedules.filterRole}</span>
                  <select className="ls-select" aria-label={strings.schedules.filterRole} value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
                    <option value="">{strings.schedules.allRoles}</option>
                    {roles.map((r) => <option key={r.id} value={String(r.id)}>{r.name}</option>)}
                  </select>
                </label>
                <label className="ls-field ls-field--narrow">
                  <span className="ls-label">{strings.schedules.filterShiftBlock}</span>
                  <select className="ls-select" aria-label={strings.schedules.filterShiftBlock} value={blockFilter} onChange={(e) => setBlockFilter(e.target.value)}>
                    <option value="">{strings.schedules.allShiftBlocks}</option>
                    {shiftBlocks.map((b) => <option key={b.id} value={String(b.id)}>{b.name}</option>)}
                  </select>
                </label>
              </div>
            </div>
            <p className="ls-muted" style={{ marginBottom: 8 }}>{strings.schedules.gridHint}</p>
            {isDraft && days.some((d) => isPastDate(d)) ? (
              <Alert kind="warning">{strings.schedules.pastDatesLocked}</Alert>
            ) : null}

            <div className="ls-table-wrap" style={{ overflowX: "auto" }}>
              <table className="ls-table" role="grid" aria-label={strings.schedules.gridTitle}>
                <thead>
                  <tr>
                    <th scope="col">{strings.schedules.colEmployee}</th>
                    {days.map((d) => <th scope="col" key={d}>{dayLabel(d)}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {visibleEmployees.length === 0 ? (
                    <tr><td colSpan={8} className="ls-muted">{strings.schedules.noEmployees}</td></tr>
                  ) : null}
                  {visibleEmployees.map((emp, rowIdx) => (
                    <tr key={emp.id}>
                      <th scope="row" style={{ whiteSpace: "nowrap" }}>{employeeName(emp)}</th>
                      {days.map((d, colIdx) => {
                        const k = cellKey(`e:${emp.id}`, d);
                        const cellAssignments = (assignmentIndex.get(k) ?? []).filter((a) => {
                          if (!blockFilter) return true;
                          const t = templatesById.get(a.shift_template_id);
                          return String(t?.shift_block_id ?? "") === blockFilter;
                        });
                        const a = cellAssignments[0];
                        const label = a ? templateLabel(templatesById.get(a.shift_template_id) ?? { id: a.shift_template_id }) : "—";
                        const lockMark = a?.locked ? " 🔒" : "";
                        const pastLocked = isPastDate(d);
                        return (
                          <td key={d} role="gridcell">
                            <button
                              type="button"
                              data-cell-row={rowIdx}
                              data-cell-col={colIdx}
                              className="ls-button ls-button--ghost ls-button--sm"
                              style={{ minWidth: 90, width: "100%", justifyContent: "flex-start" }}
                              aria-label={`${employeeName(emp)} ${dayLabel(d)} ${label}${a?.locked ? " locked" : ""}${pastLocked ? ` ${strings.schedules.pastDateAria}` : ""}`}
                              title={pastLocked ? strings.schedules.pastDateAria : undefined}
                              onClick={(e) => openEditor({ employeeId: emp.id, date: d, assignment: a }, e.currentTarget)}
                              onKeyDown={(e) => onCellKeyDown(e, rowIdx, colIdx, { employeeId: emp.id, date: d, assignment: a })}
                              disabled={pastLocked || (!isDraft && !a)}
                            >
                              <span>{label}{lockMark}</span>
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                  {/* Open shifts row */}
                  <tr>
                    <th scope="row">{strings.schedules.openShiftRow}</th>
                    {days.map((d, colIdx) => {
                      const k = cellKey("open", d);
                      const cellAssignments = (assignmentIndex.get(k) ?? []).filter((a) => {
                        if (!blockFilter) return true;
                        const t = templatesById.get(a.shift_template_id);
                        return String(t?.shift_block_id ?? "") === blockFilter;
                      });
                      const count = cellAssignments.length;
                      const pastLocked = isPastDate(d);
                      return (
                        <td key={d} role="gridcell">
                          <button
                            type="button"
                            data-cell-row={visibleEmployees.length}
                            data-cell-col={colIdx}
                            className="ls-button ls-button--ghost ls-button--sm"
                            style={{ minWidth: 90, width: "100%", justifyContent: "flex-start" }}
                            aria-label={`${strings.schedules.openShiftRow} ${dayLabel(d)} ${count}${pastLocked ? ` ${strings.schedules.pastDateAria}` : ""}`}
                            title={pastLocked ? strings.schedules.pastDateAria : undefined}
                            onClick={(e) => openEditor({ employeeId: null, date: d, assignment: cellAssignments[0] }, e.currentTarget)}
                            onKeyDown={(e) => onCellKeyDown(e, visibleEmployees.length, colIdx, { employeeId: null, date: d, assignment: cellAssignments[0] })}
                            disabled={pastLocked || !isDraft}
                          >
                            {count > 0 ? `${count} open` : "—"}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                </tbody>
              </table>
            </div>
            {filteredEmployees.length > ROW_WINDOW ? (
              <div className="ls-flex-row" style={{ gap: 8, marginTop: 8, alignItems: "center" }}>
                <Button size="sm" variant="secondary" disabled={rowWindowStart === 0} onClick={() => setRowWindowStart((s) => Math.max(0, s - ROW_WINDOW))}>{strings.schedules.prevRows}</Button>
                <span className="ls-muted">Rows {rowWindowStart + 1}–{Math.min(filteredEmployees.length, rowWindowStart + ROW_WINDOW)} of {filteredEmployees.length}</span>
                <Button size="sm" variant="secondary" disabled={rowWindowStart + ROW_WINDOW >= filteredEmployees.length} onClick={() => setRowWindowStart((s) => s + ROW_WINDOW)}>{strings.schedules.nextRows}</Button>
              </div>
            ) : null}
          </section>

          <section className="ls-panel">
            <div className="ls-panel__header">
              <h3 className="ls-panel__title">{strings.schedules.coverageTitle}</h3>
              <span className="ls-muted">
                {coverage.source === "solver" ? strings.schedules.coverageSourceSolver : coverage.source === "demand" ? strings.schedules.coverageSourceDemand : strings.schedules.coverageSourceNone}
              </span>
            </div>
            <div className="ls-table-wrap">
              <table className="ls-table">
                <thead>
                  <tr>
                    <th>{strings.schedules.day}</th>
                    <th>{strings.schedules.filterShiftBlock}</th>
                    <th>{strings.schedules.required}</th>
                    <th>{strings.schedules.assigned}</th>
                    <th>{strings.schedules.shortfall}</th>
                  </tr>
                </thead>
                <tbody>
                  {coverage.cells.length === 0 ? (
                    <tr><td colSpan={5} className="ls-muted">{strings.schedules.noDemandTarget}</td></tr>
                  ) : coverage.cells.map((c) => {
                    const short = c.required !== null ? Math.max(0, c.required - c.assigned) : null;
                    const blockName = shiftBlocks.find((b) => b.id === c.shiftBlockId)?.name ?? `Block #${c.shiftBlockId}`;
                    return (
                      <tr key={c.key}>
                        <td>{shortDay(c.date)}</td>
                        <td>{blockName}</td>
                        <td>{c.required === null ? strings.schedules.noDemandTarget : c.required}</td>
                        <td>{c.assigned}</td>
                        <td style={short && short > 0 ? { color: "#b45309", fontWeight: 600 } : undefined}>
                          {short === null ? "—" : short > 0 ? `${short} short` : "OK"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{strings.schedules.warningsTitle}</h3>
            {warnings.length === 0 ? <p className="ls-muted">No warnings detected.</p> : (
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {warnings.map((w) => (
                  <li key={w.id} style={{ marginBottom: 6 }}>
                    <span>{w.message}</span>
                    {w.date && w.employeeId ? (
                      <Button size="sm" variant="ghost" onClick={() => {
                        const empIndex = filteredEmployees.findIndex((e) => e.id === w.employeeId);
                        const colIndex = days.indexOf(w.date ?? "");
                        if (empIndex >= 0 && colIndex >= 0) {
                          if (empIndex < rowWindowStart || empIndex >= rowWindowStart + ROW_WINDOW) setRowWindowStart(Math.floor(empIndex / ROW_WINDOW) * ROW_WINDOW);
                          setTimeout(() => focusCell(empIndex - (Math.floor(empIndex / ROW_WINDOW) * ROW_WINDOW), colIndex), 0);
                        }
                      }}>{strings.schedules.focus}</Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{strings.schedules.summaryTitle}</h3>
            <div className="ls-kv" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 8 }}>
              <div><strong>{strings.schedules.totalAssigned}:</strong> {summary.totalAssigned}</div>
              <div><strong>{strings.schedules.openShifts}:</strong> {summary.openShifts}</div>
              <div><strong>{strings.schedules.shortfall}:</strong> {shortfallCells.reduce((n, c) => n + Math.max(0, (c.required ?? 0) - c.assigned), 0)}</div>
              <div><strong>{strings.schedules.hoursMinMax}:</strong> {summary.minHours === null ? strings.schedules.notAvailable : `${summary.minHours.toFixed(1)} / ${summary.maxHours?.toFixed(1)} / ${summary.spread?.toFixed(1)} h`}</div>
              <div><strong>{strings.schedules.weekendCount}:</strong> {summary.weekendCount}</div>
              <div><strong>Max hours/week:</strong> {maxHoursPerWeek ?? strings.schedules.notAvailable}</div>
              <div><strong>Max consecutive days:</strong> {maxConsecutiveDays ?? strings.schedules.notAvailable}</div>
              <div><strong>Solver time cap:</strong> {String((solverDefaults?.time_limit_seconds ?? solverDefaults?.max_seconds ?? "not available"))}</div>
            </div>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{strings.schedules.actionsTitle}</h3>
            <p className="ls-muted">{strings.schedules.actionsHint}</p>
            {!isDraft ? <Alert kind="info">{strings.schedules.actionsDraftOnly}</Alert> : null}
            {solverActionMsg ? <Alert kind="success">{solverActionMsg}</Alert> : null}
            {solverActionErr ? <Alert kind="error">{solverActionErr}</Alert> : null}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end", marginTop: 8 }}>
              <Button onClick={() => void runSolverAction("generate")} disabled={!isDraft || solverActionBusy !== null}>
                {solverActionBusy === "generate" ? strings.schedules.generating : strings.schedules.generateAction}
              </Button>
              <Button variant="secondary" onClick={() => void runSolverAction("re-solve")} disabled={!isDraft || solverActionBusy !== null}>
                {solverActionBusy === "re-solve" ? strings.schedules.reSolving : strings.schedules.reSolveAction}
              </Button>
              <label style={{ display: "grid", gap: 4 }}>
                <span className="ls-label">{strings.schedules.whatIfLabel}</span>
                <input className="ls-input" value={whatIfLabel} onChange={(e) => setWhatIfLabel(e.target.value)} placeholder={strings.schedules.whatIfPlaceholder} disabled={!isDraft || solverActionBusy !== null} />
              </label>
              <Button variant="secondary" onClick={() => void runSolverAction("what-if")} disabled={!isDraft || solverActionBusy !== null}>
                {solverActionBusy === "what-if" ? strings.schedules.runningWhatIf : strings.schedules.runWhatIf}
              </Button>
            </div>
            <div style={{ marginTop: 8, fontSize: 13 }} className="ls-muted">
              <div><strong>{strings.schedules.actionsSource}</strong> {strings.schedules.actionsSourceValue} <strong>{strings.schedules.actionsLockBehavior}</strong> {strings.schedules.actionsLockBehaviorValue} <strong>{strings.schedules.actionsWhatIf}</strong> {strings.schedules.actionsWhatIfValue}</div>
            </div>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{strings.schedules.explainTitle}</h3>
            {solverRuns.filter((r) => r.schedule_id === id).length === 0 ? (
              <p className="ls-muted">{strings.schedules.solverNoData}</p>
            ) : null}
            {(() => {
              const run = solverRuns.find((r) => r.schedule_id === id);
              const meta = (run?.stats ?? run?.result ?? {}) as Record<string, unknown>;
              const infeasible = run?.status === "infeasible" || run?.status === "failed" || Boolean(meta.infeasible);
              const fallback = Boolean(meta.fallback_used ?? meta.pattern_fallback ?? meta.use_pattern_fallback);
              const params = (run?.params ?? {}) as Record<string, unknown>;
              const whatIf = Boolean(params.what_if ?? meta.what_if);
              const whatIfLabel = String(params.what_if_label ?? meta.what_if_label ?? "");
              const baseline = (meta.baseline ?? null) as Record<string, unknown> | null;
              const delta = (meta.delta ?? null) as Record<string, unknown> | null;
              return (
                <>
                  {run ? <p className="ls-muted">{`Latest run #${run.id} · status `}<strong>{run.status}</strong>{whatIf ? <>{` · `}<strong>{"WHAT-IF"}</strong>{whatIfLabel ? ` (${whatIfLabel})` : ""}</> : ""}</p> : null}
                  {infeasible ? <p style={{ color: "#b45309" }}>{strings.schedules.solverInfeasible} {run?.error_summary ? `(${run.error_summary})` : ""}</p> : null}
                  {fallback ? <p>{strings.schedules.useFallback}</p> : null}
                  {whatIf && baseline ? (
                    <div className="ls-muted" style={{ fontSize: 13 }}>
                      <div><strong>{strings.schedules.whatIfBaseline}</strong> {`assigned ${String(baseline.assigned_count ?? "?")}, open ${String(baseline.open_shift_count ?? "?")}`}</div>
                      <div><strong>{strings.schedules.whatIfResult}</strong> {`assigned ${String(meta.assigned_count ?? "?")}, open ${String(meta.open_shift_count ?? "?")}, shortfall ${String(meta.shortfall_total ?? "?")}`}</div>
                      {delta ? <div><strong>{strings.schedules.whatIfDelta}</strong> {`assigned ${String(delta.assigned_count ?? "?")}, open ${String(delta.open_shift_count ?? "?")}`}</div> : null}
                      <div>{strings.schedules.whatIfNoMutation}</div>
                    </div>
                  ) : null}
                </>
              );
            })()}
            {shortfallCells.length === 0 ? <p className="ls-muted">No understaffed day/shift-block cells.</p> : (
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {shortfallCells.map((c) => {
                  const blockName = shiftBlocks.find((b) => b.id === c.shiftBlockId)?.name ?? `Block #${c.shiftBlockId}`;
                  const short = Math.max(0, (c.required ?? 0) - c.assigned);
                  return (
                    <li key={c.key} style={{ marginBottom: 6 }}>
                      <strong>{dayLabel(c.date)} · {blockName}:</strong> short {short} ({strings.schedules.assigned} {c.assigned}, {strings.schedules.required} {c.required}). {strings.schedules.shortageAssignOpen} {strings.schedules.shortageAdjust} {strings.schedules.shortagePublishOpen}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {editing && isDraft ? (
            <div className="ls-modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) closeEditor(); }}>
              <div className="ls-modal" role="dialog" aria-modal="true" aria-label={strings.schedules.editorTitle} ref={panelRef} tabIndex={-1}
                onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); closeEditor(); } }}>
                <h2 className="ls-modal__title">{strings.schedules.editorTitle}</h2>
                <p className="ls-muted">
                  {editing.employeeId === null ? strings.schedules.openShiftRow : (employeeName(employees.find((x) => x.id === editing.employeeId) ?? { id: editing.employeeId }))} · {dayLabel(editing.date)}
                </p>
                {panelError ? <Alert kind="error">{panelError}</Alert> : null}
                <div className="ls-form" style={{ display: "grid", gap: 10 }}>
                  <label className="ls-field">
                    <span className="ls-label">{strings.schedules.editorShift}</span>
                    <select className="ls-select" aria-label={strings.schedules.editorShift} value={editTemplateId} onChange={(e) => setEditTemplateId(e.target.value)}>
                      <option value="">Select…</option>
                      {shiftTemplates.map((t) => (
                        <option key={t.id} value={String(t.id)}>{templateLabel(t)}</option>
                      ))}
                    </select>
                  </label>
                  <label className="ls-field" style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <input type="checkbox" checked={editOpenShift} onChange={(e) => setEditOpenShift(e.target.checked)} />
                    <span>{strings.schedules.editorOpenShift}</span>
                  </label>
                  <label className="ls-field" style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <input type="checkbox" checked={editLocked} onChange={(e) => setEditLocked(e.target.checked)} />
                    <span>{strings.schedules.editorLock}</span>
                  </label>
                </div>
                <div className="ls-modal__actions" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <Button onClick={() => void saveEditor()} disabled={saving}>{strings.schedules.editorSave}</Button>
                  {editing.assignment ? <Button variant="danger" onClick={() => void clearEditingAssignment()} disabled={saving}>{strings.schedules.editorNoShift}</Button> : null}
                  {editing.assignment ? (
                    <Button variant="secondary" onClick={() => void toggleLock(editing.assignment!)} disabled={saving}>
                      {editing.assignment.locked ? strings.schedules.unlock : strings.schedules.lock}
                    </Button>
                  ) : null}
                  <Button variant="secondary" onClick={closeEditor}>{strings.schedules.editorCancel}</Button>
                </div>
              </div>
            </div>
          ) : null}

          {approvalDialog ? (
            <Modal
              title={
                approvalDialog === "submit"
                  ? strings.schedules.submitApprovalTitle
                  : approvalDialog === "approve"
                    ? strings.schedules.approveApprovalTitle
                    : strings.schedules.rejectApprovalTitle
              }
              onClose={() => { if (!approvalBusy) setApprovalDialog(null); }}
              actions={
                <>
                  <Button variant="secondary" onClick={() => setApprovalDialog(null)} disabled={approvalBusy}>{strings.schedules.editorCancel}</Button>
                  <Button
                    variant={approvalDialog === "reject" ? "danger" : "primary"}
                    onClick={() => void submitApprovalDecision()}
                    disabled={approvalBusy}
                  >
                    {approvalDialog === "submit"
                      ? strings.schedules.submitApproval
                      : approvalDialog === "approve"
                        ? strings.schedules.confirmApprove
                        : strings.schedules.confirmReject}
                  </Button>
                </>
              }
            >
              {approvalError ? <Alert kind="error">{approvalError}</Alert> : null}
              <label className="ls-field">
                <span className="ls-label">
                  {approvalDialog === "reject"
                    ? strings.schedules.rejectionNoteLabel
                    : strings.schedules.approvalNoteLabel}
                </span>
                <textarea
                  className="ls-input"
                  rows={3}
                  placeholder={strings.schedules.approvalNotePlaceholder}
                  value={approvalNote}
                  onChange={(event) => setApprovalNote(event.target.value)}
                />
              </label>
            </Modal>
          ) : null}

          {publishOpen ? (
            <Modal
              title={strings.schedules.publishDialogTitle}
              onClose={() => { if (!publishing) setPublishOpen(false); }}
              actions={
                <>
                  <Button variant="secondary" onClick={() => setPublishOpen(false)} disabled={publishing}>{strings.schedules.editorCancel}</Button>
                  <Button onClick={() => void confirmPublish()} disabled={publishing || hasHardViolations}>{strings.schedules.publishConfirm}</Button>
                </>
              }
            >
              {publishError ? <Alert kind="error">{publishError}</Alert> : null}
              <p className="ls-muted">{strings.schedules.publishNotifyNote}</p>
              <h3>{strings.schedules.publishChecklist}</h3>
              <ul>
                <li>
                  <strong>{strings.schedules.publishHardViolations}:</strong>{" "}
                  {hasHardViolations ? <span style={{ color: "#b91c1c" }}>{strings.schedules.publishBlocking} ({hardViolations.length})</span> : strings.schedules.publishHardViolationsNone}
                </li>
                <li><strong>{strings.schedules.publishOpenShifts}:</strong> {openShiftCount > 0 ? <span style={{ color: "#b45309" }}>{strings.schedules.publishWarning} ({openShiftCount})</span> : "0"}</li>
                <li><strong>{strings.schedules.publishHoursOverMax}:</strong> {hasOverMax ? <span style={{ color: "#b91c1c" }}>{strings.schedules.publishBlocking}</span> : "OK"}</li>
                <li><strong>{strings.schedules.publishConflicts}:</strong> {hasConflicts ? <span style={{ color: "#b91c1c" }}>{strings.schedules.publishBlocking}</span> : "OK"}</li>
              </ul>

              <h3>{strings.schedules.compareTitle}</h3>
              {publishCompareLoading ? <p className="ls-muted">{strings.schedules.loading}</p> : null}
              {publishNoPrevious ? <p className="ls-muted">{strings.schedules.compareNoPrevious}</p> : null}
              {publishCompare ? (
                <div>
                  {publishCompare.added.length === 0 && publishCompare.removed.length === 0 && publishCompare.changed.length === 0 ? (
                    <p className="ls-muted">{strings.schedules.compareNone}</p>
                  ) : (
                    <div style={{ display: "grid", gap: 8 }}>
                      <div><strong>{strings.schedules.compareAdded}:</strong> {publishCompare.added.length}</div>
                      <ul>{publishCompare.added.slice(0, 10).map((a) => <li key={`a-${a.id}`}>{a.date} · emp {a.employee_id ?? "open"} · tpl {a.shift_template_id}</li>)}</ul>
                      <div><strong>{strings.schedules.compareRemoved}:</strong> {publishCompare.removed.length}</div>
                      <ul>{publishCompare.removed.slice(0, 10).map((a) => <li key={`r-${a.id}`}>{a.date} · emp {a.employee_id ?? "open"} · tpl {a.shift_template_id}</li>)}</ul>
                      <div><strong>{strings.schedules.compareChanged}:</strong> {publishCompare.changed.length}</div>
                      <ul>{publishCompare.changed.slice(0, 10).map((c) => <li key={`c-${c.after.id}`}>{c.after.date} · emp {c.after.employee_id ?? "open"} · locked {String(c.before.locked)} → {String(c.after.locked)}</li>)}</ul>
                    </div>
                  )}
                </div>
              ) : null}
            </Modal>
          ) : null}
        </>
      )}
    </div>
  );
}
