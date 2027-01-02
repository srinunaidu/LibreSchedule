// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router";

import {
  scheduleEditorApi,
  type EditorAssignmentInput,
  type ScheduleEditorState,
} from "../api/scheduleEditor";
import { orgApi } from "../api/org";
import { schedulesApi, type ScheduleAssignment } from "../api/schedules";
import { workforceApi } from "../api/workforce";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button } from "../components/ui";
import { strings, t } from "../i18n/strings";
import {
  buildAssignmentIndex,
  cellKey,
  dayLabel,
  employeeName,
  templateLabel,
  weekDays,
  type EmployeeRef,
  type ShiftTemplateRef,
} from "./scheduleEditorUtils";

type EditingCell = {
  date: string;
  employeeId: number | null;
  assignment?: ScheduleAssignment;
};

type AssignmentFields = {
  employee_id: number | null;
  shift_template_id: number;
  date: string;
  locked: boolean;
  source: string;
};

type HistoryEntry =
  | { kind: "create"; after: ScheduleAssignment }
  | { kind: "delete"; before: ScheduleAssignment }
  | { kind: "update"; before: ScheduleAssignment; after: ScheduleAssignment };

function fieldsOf(a: ScheduleAssignment): AssignmentFields {
  return {
    employee_id: a.employee_id,
    shift_template_id: a.shift_template_id,
    date: a.date,
    locked: a.locked,
    source: a.source,
  };
}

function minutesOfTime(value: unknown): number | null {
  if (typeof value !== "string") return null;
  const m = value.match(/^(\d{2}):(\d{2})/);
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]);
}

function templateWindow(tpl: ShiftTemplateRef | undefined): [number, number] | null {
  if (!tpl) return null;
  const start = minutesOfTime(tpl.start_time);
  if (start === null) return null;
  const dur = Number(tpl.duration_minutes ?? 0);
  return [start, start + dur];
}

export function AdvancedScheduleEditorPage() {
  const { scheduleId } = useParams();
  const id = Number(scheduleId);
  const { user } = useAuth();
  const s = strings.scheduleEditorPage;
  const role = user?.role_code ?? "";

  const [state, setState] = useState<ScheduleEditorState | null>(null);
  const [employees, setEmployees] = useState<EmployeeRef[]>([]);
  const [templates, setTemplates] = useState<ShiftTemplateRef[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [query, setQuery] = useState("");
  const [blockFilter, setBlockFilter] = useState("");

  const [editing, setEditing] = useState<EditingCell | null>(null);
  const [editTemplateId, setEditTemplateId] = useState("");
  const [editOpenShift, setEditOpenShift] = useState(false);
  const [editLocked, setEditLocked] = useState(false);
  const [editReason, setEditReason] = useState("");
  const [panelError, setPanelError] = useState<string | null>(null);

  const [bulkSource, setBulkSource] = useState("");
  const [bulkTarget, setBulkTarget] = useState("");
  const [bulkReplace, setBulkReplace] = useState(false);
  const [bulkReason, setBulkReason] = useState("");
  const [bulkConfirm, setBulkConfirm] = useState<
    "copy_day" | "clear_day" | "copy_previous_week" | "copy_remaining" | null
  >(null);
  const [bulkError, setBulkError] = useState<string | null>(null);

  const [selectedCells, setSelectedCells] = useState<Set<string>>(new Set());
  const [bulkTemplateId, setBulkTemplateId] = useState("");
  const [cellReason, setCellReason] = useState("");
  const [cellsError, setCellsError] = useState<string | null>(null);

  const [undoStack, setUndoStack] = useState<HistoryEntry[]>([]);
  const [redoStack, setRedoStack] = useState<HistoryEntry[]>([]);
  const undoRef = useRef<HistoryEntry[]>([]);
  const redoRef = useRef<HistoryEntry[]>([]);
  undoRef.current = undoStack;
  redoRef.current = redoStack;

  const [approvalOpen, setApprovalOpen] = useState(false);
  const [approvalNote, setApprovalNote] = useState("");
  const [approvalError, setApprovalError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    const res = await scheduleEditorApi.get(id);
    if (!res.ok) {
      setError(res.error.detail || s.loadError);
      setLoading(false);
      return;
    }
    setState(res.data);
    const siteId = res.data.schedule.site_id;
    const [empRes, tplRes] = await Promise.all([
      workforceApi.listEmployees({ page: 1, page_size: 200, site_id: siteId }),
      orgApi.list("shift-templates", { page: 1, page_size: 200, site_id: siteId }),
    ]);
    if (empRes.ok) setEmployees((empRes.data.items ?? []) as EmployeeRef[]);
    if (tplRes.ok) setTemplates((tplRes.data.items ?? []) as ShiftTemplateRef[]);
    const unlocked = res.data.days.filter((d) => !d.locked);
    setBulkSource((prev) => prev || res.data.days[0]?.date || "");
    setBulkTarget((prev) => prev || unlocked[0]?.date || "");
    setLoading(false);
  }, [id, s.loadError]);

  useEffect(() => {
    void load();
  }, [load]);

  const days = useMemo(() => state?.days ?? [], [state?.days]);
  const editable = Boolean(state?.editable);
  const editableDates = useMemo(
    () => new Set(days.filter((d) => !d.locked).map((d) => d.date)),
    [days],
  );
  const templatesById = useMemo(
    () => new Map(templates.map((tpl) => [tpl.id, tpl])),
    [templates],
  );
  const assignmentIndex = useMemo(
    () => buildAssignmentIndex(state?.assignments ?? []),
    [state?.assignments],
  );
  const blockIds = useMemo(() => {
    const ids = new Set<number>();
    for (const tpl of templates) {
      if (typeof tpl.shift_block_id === "number") ids.add(tpl.shift_block_id);
    }
    return Array.from(ids).sort((a, b) => a - b);
  }, [templates]);

  const leaveByKey = useMemo(() => {
    const map = new Map<string, { full: boolean; partial: string }>();
    const weekStart = state?.schedule.week_start;
    if (!weekStart) return map;
    const week = weekDays(weekStart);
    for (const req of state?.time_off ?? []) {
      for (const day of week) {
        if (day >= req.start_date && day <= req.end_date) {
          map.set(`${req.employee_id}:${day}`, {
            full: req.partial_day === "full",
            partial: req.partial_day,
          });
        }
      }
    }
    return map;
  }, [state?.time_off, state?.schedule.week_start]);

  const availabilityFor = useCallback(
    (employeeId: number, date: string): string => {
      if (!state) return "";
      const overrideRows = (state.availability_overrides ?? []).filter(
        (o) => o.employee_id === employeeId && o.date === date,
      );
      const fmt = (item: { kind: string; start_time: string | null; end_time: string | null }) =>
        item.start_time || item.end_time
          ? `${item.kind === "unavailable" ? "× " : ""}${item.start_time ?? ""}–${item.end_time ?? ""}`
          : item.kind === "unavailable"
            ? "Unavailable"
            : "Available";
      if (overrideRows.length > 0) {
        return overrideRows.map(fmt).join(", ");
      }
      const weekday = new Date(`${date}T00:00:00Z`).getUTCDay() || 7;
      const rules = (state.availability_rules ?? []).filter(
        (r) => r.employee_id === employeeId && r.weekday === weekday,
      );
      if (rules.length === 0) return "";
      return rules.map(fmt).join(", ");
    },
    [state],
  );

  const isAvailableFor = useCallback(
    (employeeId: number, date: string, templateId: number): boolean => {
      if (!state) return true;
      const tmpl = templatesById.get(templateId);
      const window = templateWindow(tmpl);
      if (!window) return true;
      const [shiftStart, shiftEnd] = window;
      const cover = (item: { start_time: string | null; end_time: string | null }) => {
        const ws = minutesOfTime(item.start_time);
        const we = minutesOfTime(item.end_time);
        if (ws === null || we === null) return true;
        return ws <= shiftStart && shiftEnd <= we;
      };
      const overlap = (item: { start_time: string | null; end_time: string | null }) => {
        const ws = minutesOfTime(item.start_time);
        const we = minutesOfTime(item.end_time);
        if (ws === null || we === null) return true;
        return shiftStart < we && ws < shiftEnd;
      };
      const overrides = (state.availability_overrides ?? []).filter(
        (o) => o.employee_id === employeeId && o.date === date,
      );
      if (overrides.length > 0) {
        const unavailable = overrides.some(
          (o) => o.kind === "unavailable" && overlap(o),
        );
        if (unavailable) return false;
        const avail = overrides.filter((o) => o.kind === "available");
        return avail.length === 0 || avail.some(cover);
      }
      const weekday = new Date(`${date}T00:00:00Z`).getUTCDay() || 7;
      const rules = (state.availability_rules ?? []).filter(
        (r) => r.employee_id === employeeId && r.weekday === weekday,
      );
      if (rules.length === 0) return true;
      if (rules.some((r) => r.kind === "unavailable" && overlap(r))) return false;
      const avail = rules.filter((r) => r.kind === "available");
      return avail.length === 0 || avail.some(cover);
    },
    [state, templatesById],
  );

  const filteredEmployees = useMemo(() => {
    const q = query.trim().toLowerCase();
    return employees.filter((emp) => {
      if (emp.active === false) return false;
      if (q) {
        const name = employeeName(emp).toLowerCase();
        if (!name.includes(q) && !String(emp.employee_number ?? "").toLowerCase().includes(q)) {
          return false;
        }
      }
      if (blockFilter) {
        const empId = emp.id;
        const hasBlock = (state?.assignments ?? []).some((a) => {
          if (a.employee_id !== empId) return false;
          const tpl = templatesById.get(a.shift_template_id);
          return String(tpl?.shift_block_id ?? "") === blockFilter;
        });
        if (!hasBlock) return false;
      }
      return true;
    });
  }, [employees, query, blockFilter, state?.assignments, templatesById]);

  const conflictItems = useMemo(() => {
    const out: Array<{ key: string; employeeId: number; date: string; kind: "leave" | "availability" }> = [];
    for (const a of state?.assignments ?? []) {
      if (a.employee_id === null) continue;
      const leave = leaveByKey.get(`${a.employee_id}:${a.date}`);
      if (leave && leave.full) {
        out.push({ key: `leave-${a.id}`, employeeId: a.employee_id, date: a.date, kind: "leave" });
      }
      if (!isAvailableFor(a.employee_id, a.date, a.shift_template_id)) {
        out.push({ key: `avail-${a.id}`, employeeId: a.employee_id, date: a.date, kind: "availability" });
      }
    }
    return out;
  }, [state?.assignments, leaveByKey, isAvailableFor]);

  function cellAssignmentsFor(employeeId: number | null, date: string): ScheduleAssignment[] {
    const key = employeeId === null ? cellKey("open", date) : cellKey(`e:${employeeId}`, date);
    return (assignmentIndex.get(key) ?? []).filter((a) => {
      if (!blockFilter) return true;
      const tpl = templatesById.get(a.shift_template_id);
      return String(tpl?.shift_block_id ?? "") === blockFilter;
    });
  }

  function openEditor(day: string, employeeId: number | null, assignment?: ScheduleAssignment) {
    if (!editable || !editableDates.has(day)) return;
    setEditing({ date: day, employeeId, assignment });
    setEditTemplateId(assignment ? String(assignment.shift_template_id) : "");
    setEditOpenShift(assignment ? assignment.employee_id === null : employeeId === null);
    setEditLocked(assignment?.locked ?? false);
    setEditReason("");
    setPanelError(null);
  }

  function pushHistory(entry: HistoryEntry) {
    setUndoStack((prev) => [...prev.slice(-49), entry]);
    setRedoStack([]);
  }

  async function saveEditing() {
    if (!editing || !state) return;
    const templateId = Number(editTemplateId);
    if (!Number.isInteger(templateId) || templateId <= 0) {
      setPanelError(s.saveError);
      return;
    }
    setSaving(true);
    setPanelError(null);
    try {
      if (editing.assignment) {
        const before = editing.assignment;
        const res = await scheduleEditorApi.updateAssignment(state.schedule.id, before.id, {
          employee_id: editOpenShift ? null : before.employee_id ?? editing.employeeId,
          shift_template_id: templateId,
          date: editing.date,
          locked: editLocked,
          reason: editReason.trim() || null,
        });
        if (!res.ok) {
          setPanelError(res.error.detail || s.saveError);
          return;
        }
        pushHistory({ kind: "update", before, after: res.data });
      } else {
        const body: EditorAssignmentInput = {
          employee_id: editOpenShift ? null : editing.employeeId,
          shift_template_id: templateId,
          date: editing.date,
          locked: editLocked,
          source: "manual",
          reason: editReason.trim() || null,
        };
        const res = await scheduleEditorApi.createAssignment(state.schedule.id, body);
        if (!res.ok) {
          setPanelError(res.error.detail || s.saveError);
          return;
        }
        pushHistory({ kind: "create", after: res.data });
      }
      setNotice(s.saved);
      setEditing(null);
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function deleteEditing() {
    if (!editing?.assignment || !state) return;
    setSaving(true);
    setPanelError(null);
    try {
      const deleted = editing.assignment;
      const res = await scheduleEditorApi.deleteAssignment(
        state.schedule.id,
        deleted.id,
        editReason.trim() || undefined,
      );
      if (!res.ok) {
        setPanelError(res.error.detail || s.deleteError);
        return;
      }
      pushHistory({ kind: "delete", before: deleted });
      setNotice(s.deleted);
      setEditing(null);
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function applyHistory(entry: HistoryEntry, undo: boolean): Promise<HistoryEntry | null> {
    if (!state) return null;
    const sid = state.schedule.id;
    if (entry.kind === "create") {
      if (undo) {
        const res = await scheduleEditorApi.deleteAssignment(sid, entry.after.id, "Undo");
        if (!res.ok) {
          setError(res.error.detail || s.undoError);
          return null;
        }
        return entry;
      }
      const res = await scheduleEditorApi.createAssignment(sid, {
        ...fieldsOf(entry.after),
        reason: "Redo",
      });
      if (!res.ok) {
        setError(res.error.detail || s.undoError);
        return null;
      }
      return { kind: "create", after: res.data };
    }
    if (entry.kind === "delete") {
      if (undo) {
        const res = await scheduleEditorApi.createAssignment(sid, {
          ...fieldsOf(entry.before),
          reason: "Undo",
        });
        if (!res.ok) {
          setError(res.error.detail || s.undoError);
          return null;
        }
        return { kind: "delete", before: res.data };
      }
      const res = await scheduleEditorApi.deleteAssignment(sid, entry.before.id, "Redo");
      if (!res.ok) {
        setError(res.error.detail || s.undoError);
        return null;
      }
      return entry;
    }
    const source = undo ? entry.before : entry.after;
    const target = undo ? entry.after : entry.before;
    const res = await scheduleEditorApi.updateAssignment(sid, target.id, {
      ...fieldsOf(source),
      reason: undo ? "Undo" : "Redo",
    });
    if (!res.ok) {
      setError(res.error.detail || s.undoError);
      return null;
    }
    const updated = res.data;
    return undo
      ? { kind: "update", before: entry.before, after: updated }
      : { kind: "update", before: updated, after: entry.after };
  }

  async function undo() {
    if (saving || undoRef.current.length === 0) return;
    const entry = undoRef.current[undoRef.current.length - 1];
    setSaving(true);
    try {
      const next = await applyHistory(entry, true);
      if (!next) return;
      setUndoStack((prev) => prev.slice(0, -1));
      setRedoStack((prev) => [...prev, next]);
      setNotice(s.undoDone);
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function redo() {
    if (saving || redoRef.current.length === 0) return;
    const entry = redoRef.current[redoRef.current.length - 1];
    setSaving(true);
    try {
      const next = await applyHistory(entry, false);
      if (!next) return;
      setRedoStack((prev) => prev.slice(0, -1));
      setUndoStack((prev) => [...prev, next]);
      setNotice(s.redoDone);
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function runBulk(kind: "copy_day" | "clear_day" | "copy_previous_week") {
    if (!state) return;
    setSaving(true);
    setBulkError(null);
    setNotice(null);
    try {
      const res = await scheduleEditorApi.bulk(state.schedule.id, {
        action: kind,
        source_date: kind === "copy_day" ? bulkSource : undefined,
        target_date: kind === "copy_previous_week" ? undefined : bulkTarget,
        replace: bulkReplace,
        reason: bulkReason.trim() || null,
      });
      if (!res.ok) {
        setBulkError(res.error.detail || s.bulkError);
        setBulkConfirm(null);
        return;
      }
      setNotice(kind === "copy_previous_week" ? s.copyPreviousWeekDone : s.bulkDone);
      setBulkConfirm(null);
      setBulkReason("");
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function runCopyRemaining() {
    if (!state) return;
    const targets = days
      .filter((d) => !d.locked && d.date !== bulkSource)
      .map((d) => d.date);
    if (targets.length === 0) {
      setBulkError(s.noFutureDays);
      setBulkConfirm(null);
      return;
    }
    setSaving(true);
    setBulkError(null);
    setNotice(null);
    try {
      for (const target of targets) {
        const res = await scheduleEditorApi.bulk(state.schedule.id, {
          action: "copy_day",
          source_date: bulkSource,
          target_date: target,
          replace: bulkReplace,
          reason: bulkReason.trim() || null,
        });
        if (!res.ok) {
          const detail = res.error.detail || s.bulkError;
          setBulkError(detail);
          setBulkConfirm(null);
          return;
        }
      }
      setBulkConfirm(null);
      setNotice(s.copyToRemainingDone);
      await load();
    } finally {
      setSaving(false);
    }
  }

  function toggleCell(employeeId: number | null, date: string) {
    const key = `${employeeId === null ? "open" : employeeId}:${date}`;
    setSelectedCells((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  async function runCellsBulk(action: "assign" | "unassign") {
    if (!state || selectedCells.size === 0) return;
    if (action === "assign" && !bulkTemplateId) {
      setCellsError(s.bulkCellsError);
      return;
    }
    setSaving(true);
    setCellsError(null);
    setNotice(null);
    try {
      const cells = Array.from(selectedCells).map((key) => {
        const [emp, ...dateParts] = key.split(":");
        return {
          employee_id: emp === "open" ? null : Number(emp),
          date: dateParts.join(":"),
          shift_template_id: action === "assign" ? Number(bulkTemplateId) : undefined,
        };
      });
      const res = await scheduleEditorApi.bulkCells(state.schedule.id, {
        action,
        cells,
        reason: cellReason.trim() || null,
      });
      if (!res.ok) {
        setCellsError(res.error.detail || s.bulkCellsError);
        return;
      }
      setSelectedCells(new Set());
      setCellReason("");
      setNotice(s.bulkCellsDone);
      await load();
    } finally {
      setSaving(false);
    }
  }

  async function submitForApproval() {
    if (!state) return;
    setSaving(true);
    setApprovalError(null);
    try {
      const res = await schedulesApi.submitApproval(state.schedule.id, approvalNote.trim() || null);
      if (!res.ok) {
        setApprovalError(res.error.detail || s.approvalError);
        return;
      }
      setApprovalOpen(false);
      setNotice(s.approvalSubmitted);
      await load();
    } finally {
      setSaving(false);
    }
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const mod = e.metaKey || e.ctrlKey;
      if (!mod) return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey) {
        e.preventDefault();
        void undo();
      } else if ((key === "z" && e.shiftKey) || key === "y") {
        e.preventDefault();
        void redo();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (loading && !state) {
    return (
      <div className="ls-page-stack">
        <PageHeader title={s.title} description={s.intro} />
        <LoadingState label={s.loading} />
      </div>
    );
  }

  if (!state) {
    return (
      <div className="ls-page-stack">
        <PageHeader title={s.title} description={s.intro} />
        <Alert kind="error">{error || s.loadError}</Alert>
        <Link className="ls-button ls-button--secondary" to="/schedules">
          {s.back}
        </Link>
      </div>
    );
  }

  const hasPastDays = days.some((d) => d.locked);
  const unlockedDays = days.filter((d) => !d.locked);

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={s.title}
        description={t(s.weekLabel, { week: state.schedule.week_start })}
        actions={
          <div className="ls-flex-row">
            {role === "admin" ? (
              <Link
                className="ls-button ls-button--secondary"
                to={`/admin/schedule-audit?schedule_id=${state.schedule.id}`}
              >
                {s.viewAudit}
              </Link>
            ) : null}
            {role === "manager" && editable ? (
              <button
                className="ls-button ls-button--primary"
                type="button"
                disabled={saving}
                onClick={() => {
                  setApprovalNote("");
                  setApprovalError(null);
                  setApprovalOpen(true);
                }}
              >
                {s.submitForApproval}
              </button>
            ) : null}
            <Link className="ls-button ls-button--secondary" to={`/schedules/${state.schedule.id}`}>
              {s.back}
            </Link>
          </div>
        }
      />

      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}

      <section className="ls-panel">
        <div className="ls-flex-row" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <Badge
            tone={
              state.schedule.status === "published"
                ? "success"
                : state.schedule.status === "archived"
                  ? "neutral"
                  : "warning"
            }
          >
            {state.schedule.status}
          </Badge>
          <span className="ls-muted">{t(s.todayLabel, { today: state.today })}</span>
          <span className="ls-muted">{`${s.assignments}: ${state.assignments.length}`}</span>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={saving || undoStack.length === 0 || !editable}
            onClick={() => void undo()}
          >
            {s.undo}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={saving || redoStack.length === 0 || !editable}
            onClick={() => void redo()}
          >
            {s.redo}
          </Button>
        </div>
        {!editable ? <Alert kind="info">{state.read_only_reason || s.readOnly}</Alert> : null}
        {editable && hasPastDays ? <Alert kind="warning">{s.pastLockedNotice}</Alert> : null}
        {role === "manager" && editable ? <p className="ls-muted">{s.roleManagerHint}</p> : null}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{s.assignments}</h3>
          <div className="ls-flex-row" style={{ gap: 8, flexWrap: "wrap" }}>
            <label className="ls-field ls-field--narrow">
              <span className="ls-label">{s.filterEmployee}</span>
              <input
                className="ls-input"
                type="search"
                aria-label={s.filterEmployee}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </label>
            <label className="ls-field ls-field--narrow">
              <span className="ls-label">{strings.schedules.filterShiftBlock}</span>
              <select
                className="ls-select"
                aria-label={strings.schedules.filterShiftBlock}
                value={blockFilter}
                onChange={(event) => setBlockFilter(event.target.value)}
              >
                <option value="">{s.allShiftBlocks}</option>
                {blockIds.map((bid) => (
                  <option key={bid} value={String(bid)}>
                    {`#${bid}`}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <div className="ls-table-wrap" style={{ overflowX: "auto" }}>
          <table className="ls-table" role="grid" aria-label={s.title}>
            <thead>
              <tr>
                <th scope="col">{s.employee}</th>
                {days.map((day) => (
                  <th scope="col" key={day.date}>
                    {dayLabel(day.date)}
                    {day.locked ? ` (${s.pastLockedCell})` : ""}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredEmployees.length === 0 ? (
                <tr>
                  <td colSpan={days.length + 1} className="ls-muted">
                    {strings.schedules.noEmployees}
                  </td>
                </tr>
              ) : null}
              {filteredEmployees.map((emp) => (
                <tr key={emp.id}>
                  <th scope="row" style={{ whiteSpace: "nowrap" }}>
                    {employeeName(emp)}
                  </th>
                  {days.map((day) => {
                    const cell = cellAssignmentsFor(emp.id, day.date);
                    const assignment = cell[0];
                    const tpl = assignment ? templatesById.get(assignment.shift_template_id) : undefined;
                    const label = assignment
                      ? templateLabel(tpl ?? { id: assignment.shift_template_id })
                      : "—";
                    const disabled = day.locked || !editable;
                    const leave = leaveByKey.get(`${emp.id}:${day.date}`);
                    const availText = availabilityFor(emp.id, day.date);
                    const unavailable =
                      !!assignment &&
                      !day.locked &&
                      !isAvailableFor(emp.id, day.date, assignment.shift_template_id);
                    const selectedKey = `${emp.id}:${day.date}`;
                    return (
                      <td key={day.date} role="gridcell">
                        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                          {editable && !day.locked ? (
                            <input
                              type="checkbox"
                              aria-label={t(s.selectCell, {
                                employee: employeeName(emp),
                                date: dayLabel(day.date),
                              })}
                              checked={selectedCells.has(selectedKey)}
                              onChange={() => toggleCell(emp.id, day.date)}
                            />
                          ) : null}
                          <button
                            type="button"
                            className="ls-button ls-button--ghost ls-button--sm"
                            style={{ minWidth: 100, flex: 1, justifyContent: "flex-start" }}
                            aria-label={`${t(s.cellAria, {
                              employee: employeeName(emp),
                              date: dayLabel(day.date),
                              shift: label,
                            })}${day.locked ? ` ${s.pastLockedCell}` : !editable ? ` ${s.futureLockedCell}` : ""}`}
                            title={[
                              day.locked ? s.pastLockedCell : !editable ? s.futureLockedCell : "",
                              leave ? `${s.leaveLabel}: ${leave.partial}` : "",
                              availText ? `${s.availabilityLabel}: ${availText}` : "",
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                            disabled={disabled}
                            onClick={() => openEditor(day.date, emp.id, assignment)}
                          >
                            <span>
                              {label}
                              {assignment?.locked ? " 🔒" : ""}
                            </span>
                          </button>
                        </div>
                        <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 2 }}>
                          {leave ? (
                            <Badge tone="warning">{s.leaveBadge}</Badge>
                          ) : null}
                          {unavailable ? (
                            <Badge tone="danger">{s.unavailableBadge}</Badge>
                          ) : null}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr>
                <th scope="row">{s.openShifts}</th>
                {days.map((day) => {
                  const cell = cellAssignmentsFor(null, day.date);
                  const assignment = cell[0];
                  const disabled = day.locked || !editable;
                  const selectedKey = `open:${day.date}`;
                  return (
                    <td key={day.date} role="gridcell">
                      <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                        {editable && !day.locked ? (
                          <input
                            type="checkbox"
                            aria-label={t(s.selectCell, {
                              employee: s.openShifts,
                              date: dayLabel(day.date),
                            })}
                            checked={selectedCells.has(selectedKey)}
                            onChange={() => toggleCell(null, day.date)}
                          />
                        ) : null}
                        <button
                          type="button"
                          className="ls-button ls-button--ghost ls-button--sm"
                          style={{ minWidth: 100, flex: 1, justifyContent: "flex-start" }}
                          aria-label={`${t(s.cellAria, {
                            employee: s.openShifts,
                            date: dayLabel(day.date),
                            shift: cell.length > 0 ? `${cell.length} ${s.openShiftBadge}` : "—",
                          })}${day.locked ? ` ${s.pastLockedCell}` : !editable ? ` ${s.futureLockedCell}` : ""}`}
                          title={day.locked ? s.pastLockedCell : !editable ? s.futureLockedCell : undefined}
                          disabled={disabled}
                          onClick={() => openEditor(day.date, null, assignment)}
                        >
                          {cell.length > 0 ? `${cell.length} ${s.openShiftBadge}` : "—"}
                        </button>
                      </div>
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </div>

        {conflictItems.length > 0 ? (
          <div style={{ marginTop: 12 }}>
            <h4>{s.warningsLabel}</h4>
            <ul>
              {conflictItems.slice(0, 20).map((item) => {
                const emp = employees.find((e) => e.id === item.employeeId);
                return (
                  <li key={item.key}>
                    {`${emp ? employeeName(emp) : `#${item.employeeId}`} · ${dayLabel(item.date)} · ${
                      item.kind === "leave" ? s.leaveLabel : s.unavailableBadge
                    }`}
                  </li>
                );
              })}
            </ul>
          </div>
        ) : (
          <p className="ls-muted" style={{ marginTop: 10 }}>
            {s.noWarnings}
          </p>
        )}
      </section>

      {editable ? (
        <section className="ls-panel">
          <h3 className="ls-panel__title">{s.bulkSelectedTitle}</h3>
          {cellsError ? <Alert kind="error">{cellsError}</Alert> : null}
          <div className="ls-flex-row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
            <span>{t(s.selectedCells, { count: selectedCells.size })}</span>
            <label className="ls-field ls-field--narrow">
              <span className="ls-label">{s.bulkTemplate}</span>
              <select
                className="ls-select"
                aria-label={s.bulkTemplate}
                value={bulkTemplateId}
                onChange={(event) => setBulkTemplateId(event.target.value)}
              >
                <option value="">{s.selectShift}</option>
                {templates.map((tpl) => (
                  <option key={tpl.id} value={String(tpl.id)}>
                    {templateLabel(tpl)}
                  </option>
                ))}
              </select>
            </label>
            <label className="ls-field">
              <span className="ls-label">{s.cellReasonLabel}</span>
              <input
                className="ls-input"
                aria-label={s.cellReasonLabel}
                value={cellReason}
                placeholder={s.reasonPlaceholder}
                onChange={(event) => setCellReason(event.target.value)}
              />
            </label>
            <Button
              type="button"
              disabled={saving || selectedCells.size === 0 || !bulkTemplateId}
              onClick={() => void runCellsBulk("assign")}
            >
              {s.bulkAssign}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={saving || selectedCells.size === 0}
              onClick={() => void runCellsBulk("unassign")}
            >
              {s.bulkUnassign}
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={selectedCells.size === 0}
              onClick={() => setSelectedCells(new Set())}
            >
              {s.clearSelection}
            </Button>
          </div>
        </section>
      ) : null}

      {editable ? (
        <section className="ls-panel">
          <h3 className="ls-panel__title">{s.shellTitle}</h3>
          {bulkError ? <Alert kind="error">{bulkError}</Alert> : null}
          <div className="ls-form-grid">
            <label className="ls-field">
              <span className="ls-label">{s.bulkSource}</span>
              <select
                className="ls-select"
                aria-label={s.bulkSource}
                value={bulkSource}
                onChange={(event) => setBulkSource(event.target.value)}
              >
                {days.map((day) => (
                  <option key={day.date} value={day.date}>
                    {dayLabel(day.date)}
                  </option>
                ))}
              </select>
            </label>
            <label className="ls-field">
              <span className="ls-label">{s.bulkTarget}</span>
              <select
                className="ls-select"
                aria-label={s.bulkTarget}
                value={bulkTarget}
                onChange={(event) => setBulkTarget(event.target.value)}
              >
                {unlockedDays.map((day) => (
                  <option key={day.date} value={day.date}>
                    {dayLabel(day.date)}
                  </option>
                ))}
              </select>
            </label>
            <label className="ls-field" style={{ gridColumn: "1 / -1" }}>
              <span className="ls-label">{s.bulkReason}</span>
              <input
                className="ls-input"
                aria-label={s.bulkReason}
                value={bulkReason}
                onChange={(event) => setBulkReason(event.target.value)}
              />
            </label>
            <label className="ls-check" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={bulkReplace}
                onChange={(event) => setBulkReplace(event.target.checked)}
              />
              <span>{s.bulkReplace}</span>
            </label>
          </div>
          <div className="ls-flex-row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
            <Button
              type="button"
              disabled={saving || !bulkSource || !bulkTarget || bulkSource === bulkTarget}
              onClick={() => setBulkConfirm("copy_day")}
            >
              {s.copyDay}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={saving || !bulkSource}
              onClick={() => setBulkConfirm("copy_remaining")}
            >
              {s.copyToRemaining}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={saving}
              onClick={() => setBulkConfirm("copy_previous_week")}
            >
              {s.copyPreviousWeek}
            </Button>
            <Button
              type="button"
              variant="danger"
              disabled={saving || !bulkTarget}
              onClick={() => setBulkConfirm("clear_day")}
            >
              {s.clearDay}
            </Button>
          </div>
        </section>
      ) : null}

      {editing ? (
        <Modal
          title={s.editCell}
          onClose={() => {
            if (!saving) setEditing(null);
          }}
          actions={
            <>
              {editing.assignment ? (
                <Button variant="danger" type="button" disabled={saving} onClick={() => void deleteEditing()}>
                  {s.delete}
                </Button>
              ) : null}
              <Button
                variant="secondary"
                type="button"
                disabled={saving}
                onClick={() => setEditing(null)}
              >
                {s.cancel}
              </Button>
              <Button type="button" disabled={saving} onClick={() => void saveEditing()}>
                {saving ? s.saving : s.save}
              </Button>
            </>
          }
        >
          {panelError ? <Alert kind="error">{panelError}</Alert> : null}
          <p className="ls-muted">
            {editing.employeeId === null
              ? s.openShifts
              : employeeName(
                  employees.find((emp) => emp.id === editing.employeeId) ?? {
                    id: editing.employeeId,
                  },
                )}{" "}
            · {dayLabel(editing.date)}
          </p>
          {editing.employeeId !== null ? (
            <div className="ls-muted" style={{ marginBottom: 8 }}>
              <div>
                {`${s.availabilityLabel}: ${
                  availabilityFor(editing.employeeId, editing.date) || s.noWarnings
                }`}
              </div>
              {leaveByKey.get(`${editing.employeeId}:${editing.date}`) ? (
                <div>
                  {`${s.leaveLabel}: ${
                    leaveByKey.get(`${editing.employeeId}:${editing.date}`)?.partial
                  }`}
                </div>
              ) : null}
            </div>
          ) : null}
          <div className="ls-form" style={{ display: "grid", gap: 10 }}>
            <label className="ls-field">
              <span className="ls-label">{s.shiftTemplate}</span>
              <select
                className="ls-select"
                aria-label={s.shiftTemplate}
                value={editTemplateId}
                onChange={(event) => setEditTemplateId(event.target.value)}
              >
                <option value="">{s.selectShift}</option>
                {templates.map((tpl) => (
                  <option key={tpl.id} value={String(tpl.id)}>
                    {templateLabel(tpl)}
                  </option>
                ))}
              </select>
            </label>
            <label className="ls-check" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={editOpenShift}
                onChange={(event) => setEditOpenShift(event.target.checked)}
              />
              <span>{s.openShift}</span>
            </label>
            <label className="ls-check" style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={editLocked}
                onChange={(event) => setEditLocked(event.target.checked)}
              />
              <span>{s.lockedCheckbox}</span>
            </label>
            <label className="ls-field">
              <span className="ls-label">{s.reason}</span>
              <textarea
                className="ls-input"
                rows={2}
                aria-label={s.reason}
                placeholder={s.reasonPlaceholder}
                value={editReason}
                onChange={(event) => setEditReason(event.target.value)}
              />
            </label>
          </div>
        </Modal>
      ) : null}

      {bulkConfirm ? (
        <Modal
          title={s.shellTitle}
          onClose={() => {
            if (!saving) setBulkConfirm(null);
          }}
          actions={
            <>
              <Button
                variant="secondary"
                type="button"
                disabled={saving}
                onClick={() => setBulkConfirm(null)}
              >
                {s.cancel}
              </Button>
              <Button
                variant={bulkConfirm === "clear_day" ? "danger" : "primary"}
                type="button"
                disabled={saving}
                onClick={() => {
                  if (bulkConfirm === "copy_remaining") void runCopyRemaining();
                  else void runBulk(bulkConfirm);
                }}
              >
                {bulkConfirm === "copy_day"
                  ? s.copyDay
                  : bulkConfirm === "clear_day"
                    ? s.clearDay
                    : bulkConfirm === "copy_previous_week"
                      ? s.copyPreviousWeek
                      : s.copyToRemaining}
              </Button>
            </>
          }
        >
          <p className="ls-muted">
            {bulkConfirm === "copy_day"
              ? `${s.copyDay}: ${bulkSource} → ${bulkTarget}`
              : bulkConfirm === "clear_day"
                ? `${s.clearDay}: ${bulkTarget}`
                : bulkConfirm === "copy_previous_week"
                  ? s.copyPreviousWeek
                  : `${s.copyToRemaining}: ${bulkSource}`}
          </p>
        </Modal>
      ) : null}

      {approvalOpen ? (
        <Modal
          title={s.submitForApproval}
          onClose={() => {
            if (!saving) setApprovalOpen(false);
          }}
          actions={
            <>
              <Button
                variant="secondary"
                type="button"
                disabled={saving}
                onClick={() => setApprovalOpen(false)}
              >
                {s.cancel}
              </Button>
              <Button type="button" disabled={saving} onClick={() => void submitForApproval()}>
                {s.submitForApproval}
              </Button>
            </>
          }
        >
          {approvalError ? <Alert kind="error">{approvalError}</Alert> : null}
          <p className="ls-muted">{s.roleManagerHint}</p>
          <label className="ls-field">
            <span className="ls-label">{s.approvalNote}</span>
            <textarea
              className="ls-input"
              rows={3}
              aria-label={s.approvalNote}
              value={approvalNote}
              onChange={(event) => setApprovalNote(event.target.value)}
            />
          </label>
        </Modal>
      ) : null}
    </div>
  );
}
