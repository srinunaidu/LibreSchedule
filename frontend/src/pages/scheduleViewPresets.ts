// SPDX-License-Identifier: Apache-2.0
import type { ScheduleViewFilters } from "./scheduleViewUtils";

export const SCHEDULE_VIEW_PRESETS_VERSION = 1;
export const SCHEDULE_VIEW_PRESETS_MAX = 50;

export type ScheduleViewPresetPayload = {
  version: number;
  site_id: string | null;
  team_id: string | null;
  status: string | null;
  filters: ScheduleViewFilters;
  show_coverage: boolean;
  /** Relative week mode: "current" means do not pin absolute past week (default). */
  week_mode: "current";
};

export type ScheduleViewPreset = {
  id: string;
  name: string;
  payload: ScheduleViewPresetPayload;
  created_at: string;
  updated_at: string;
};

function storageKey(userKey: string): string {
  return `libreschedule:wsv-presets:v1:${userKey}`;
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function asStringOrNull(v: unknown): string | null {
  return typeof v === "string" && v.length > 0 ? v : null;
}

function asBool(v: unknown, fallback = false): boolean {
  return typeof v === "boolean" ? v : fallback;
}

function asPositiveIntOrNull(v: unknown): number | null {
  if (typeof v === "number" && Number.isInteger(v) && v > 0) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v);
    if (Number.isInteger(n) && n > 0) return n;
  }
  return null;
}

function normalizeStatusFilter(v: unknown): "all" | "assigned" | "open" {
  return v === "assigned" || v === "open" ? v : "all";
}

function normalizeFilters(v: unknown): ScheduleViewFilters {
  const r = isRecord(v) ? v : {};
  return {
    employeeId: asPositiveIntOrNull(r.employeeId),
    roleId: asPositiveIntOrNull(r.roleId),
    shiftTemplateId: asPositiveIntOrNull(r.shiftTemplateId),
    assignmentStatus: normalizeStatusFilter(r.assignmentStatus),
    query: typeof r.query === "string" ? r.query : "",
  };
}

function normalizePayload(v: unknown): ScheduleViewPresetPayload | null {
  if (!isRecord(v)) return null;
  const version = typeof v.version === "number" && Number.isFinite(v.version) ? v.version : 1;
  if (version !== SCHEDULE_VIEW_PRESETS_VERSION) {
    // Forward-compat: accept unknown version only if it has recognizable shape; normalize to v1.
    if (!("filters" in v) && !("show_coverage" in v)) return null;
  }
  return {
    version: SCHEDULE_VIEW_PRESETS_VERSION,
    site_id: asStringOrNull(v.site_id),
    team_id: asStringOrNull(v.team_id),
    status: asStringOrNull(v.status),
    filters: normalizeFilters(v.filters),
    show_coverage: asBool(v.show_coverage, false),
    week_mode: "current",
  };
}

function normalizePreset(v: unknown): ScheduleViewPreset | null {
  if (!isRecord(v)) return null;
  const name = typeof v.name === "string" ? v.name.trim() : "";
  if (!name) return null;
  const id = typeof v.id === "string" && v.id.trim() ? v.id : null;
  if (!id) return null;
  const payload = normalizePayload(v.payload);
  if (!payload) return null;
  const created_at = typeof v.created_at === "string" ? v.created_at : new Date(0).toISOString();
  const updated_at = typeof v.updated_at === "string" ? v.updated_at : created_at;
  return { id, name, payload, created_at, updated_at };
}

function safeParse(raw: string | null): unknown {
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function getStorage(): Storage | null {
  try {
    if (typeof window === "undefined" || !window.localStorage) return null;
    return window.localStorage;
  } catch {
    return null;
  }
}

export function loadScheduleViewPresets(userKey: string): ScheduleViewPreset[] {
  const storage = getStorage();
  if (!storage) return [];
  let rawValue: string | null = null;
  try {
    rawValue = storage.getItem(storageKey(userKey));
  } catch {
    return [];
  }
  const raw = safeParse(rawValue);
  if (!Array.isArray(raw)) return [];
  const out: ScheduleViewPreset[] = [];
  for (const item of raw) {
    const p = normalizePreset(item);
    if (p) out.push(p);
  }
  // newest-updated first, stable by name
  out.sort((a, b) => (b.updated_at.localeCompare(a.updated_at) || a.name.localeCompare(b.name)));
  return out;
}

function persist(userKey: string, presets: ScheduleViewPreset[]): boolean {
  const storage = getStorage();
  if (!storage) return false;
  try {
    storage.setItem(storageKey(userKey), JSON.stringify(presets.slice(0, SCHEDULE_VIEW_PRESETS_MAX)));
    return true;
  } catch {
    return false;
  }
}

function newId(): string {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
  } catch {
    // fall through
  }
  return `p_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export function saveScheduleViewPreset(
  userKey: string,
  name: string,
  payload: ScheduleViewPresetPayload,
): { ok: true; preset: ScheduleViewPreset; presets: ScheduleViewPreset[] } | { ok: false; error: "name_required" } {
  const trimmed = name.trim();
  if (!trimmed) return { ok: false, error: "name_required" };
  const existing = loadScheduleViewPresets(userKey);
  const now = new Date().toISOString();
  const sameName = existing.find((p) => p.name.toLowerCase() === trimmed.toLowerCase());
  let preset: ScheduleViewPreset;
  let next: ScheduleViewPreset[];
  if (sameName) {
    preset = { ...sameName, name: trimmed, payload: { ...payload, version: SCHEDULE_VIEW_PRESETS_VERSION, week_mode: "current" }, updated_at: now };
    next = [preset, ...existing.filter((p) => p.id !== sameName.id)];
  } else {
    preset = { id: newId(), name: trimmed, payload: { ...payload, version: SCHEDULE_VIEW_PRESETS_VERSION, week_mode: "current" }, created_at: now, updated_at: now };
    next = [preset, ...existing];
  }
  persist(userKey, next);
  return { ok: true, preset, presets: next };
}

export function deleteScheduleViewPreset(
  userKey: string,
  presetId: string,
): ScheduleViewPreset[] {
  const existing = loadScheduleViewPresets(userKey);
  const next = existing.filter((p) => p.id !== presetId);
  persist(userKey, next);
  return next;
}

export function buildPresetPayload(args: {
  siteId: string;
  teamId: string;
  status: string;
  filters: ScheduleViewFilters;
  showCoverage: boolean;
}): ScheduleViewPresetPayload {
  return {
    version: SCHEDULE_VIEW_PRESETS_VERSION,
    site_id: args.siteId || null,
    team_id: args.teamId || null,
    status: args.status || null,
    filters: {
      employeeId: args.filters.employeeId ?? null,
      roleId: args.filters.roleId ?? null,
      shiftTemplateId: args.filters.shiftTemplateId ?? null,
      assignmentStatus: args.filters.assignmentStatus,
      query: args.filters.query.trim(),
    },
    show_coverage: !!args.showCoverage,
    week_mode: "current",
  };
}

export function presetToSearchParams(
  current: URLSearchParams,
  preset: ScheduleViewPreset,
  todayMonday: string,
): URLSearchParams {
  const next = new URLSearchParams();
  // week_start defaults to current week (do not pin absolute past week)
  next.set("week_start", todayMonday);
  const p = preset.payload;
  if (p.site_id) next.set("site_id", p.site_id);
  if (p.team_id) next.set("team_id", p.team_id);
  next.set("status", p.status || "published");
  if (p.filters.employeeId != null) next.set("employee_id", String(p.filters.employeeId));
  if (p.filters.roleId != null) next.set("role_id", String(p.filters.roleId));
  if (p.filters.shiftTemplateId != null) next.set("shift_template_id", String(p.filters.shiftTemplateId));
  if (p.filters.assignmentStatus && p.filters.assignmentStatus !== "all") {
    next.set("assignment_status", p.filters.assignmentStatus);
  }
  if (p.filters.query.trim()) next.set("q", p.filters.query.trim());
  if (p.show_coverage) next.set("show_coverage", "1");
  // Preserve nothing else (clean apply) — but keep default semantics predictable.
  void current;
  return next;
}
