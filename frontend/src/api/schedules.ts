// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type Schedule = {
  id: number;
  site_id: number;
  week_start: string;
  version: number;
  status: "draft" | "pending_approval" | "published" | "archived" | "superseded";
  supersedes_id: number | null;
  solver_run_id: number | null;
  created_by: number | null;
  created_at: string;
  published_by: number | null;
  published_at: string | null;
  archived_at: string | null;
  notes: string | null;
  submitted_by?: number | null;
  submitted_at?: string | null;
  approval_note?: string | null;
};

export type ScheduleList = { items: Schedule[]; total: number; limit: number; offset: number };

export type ScheduleAssignment = {
  id: number;
  schedule_id: number;
  employee_id: number | null;
  shift_template_id: number;
  date: string;
  locked: boolean;
  source: string;
  created_by: number | null;
  updated_at: string;
};

export type AssignmentList = { items: ScheduleAssignment[] };

export type MeScheduleItem = {
  assignment_id: number;
  schedule_id: number;
  site_id: number;
  week_start: string;
  date: string;
  shift_template_id: number;
  source: string;
  locked: boolean;
  change_kind?: "new" | "changed" | null;
};

export type MeScheduleOut = { items: MeScheduleItem[]; next_cursor: string | null };

export type SolverRun = {
  id: number;
  schedule_id: number | null;
  site_id: number | null;
  week_start: string | null;
  status: string;
  params?: Record<string, unknown> | null;
  result?: Record<string, unknown> | null;
  stats?: Record<string, unknown> | null;
  error_summary?: string | null;
};

export type SolverRunList = { items: SolverRun[]; total?: number };

export type SolverRunCreateOut = { solver_run: SolverRun; job_id: number };
export type WhatIfRunOut = {
  source_schedule: Schedule;
  solver_run: SolverRun;
  job_id: number;
  baseline?: Record<string, unknown> | null;
  what_if: boolean;
};

export type SolverActionIn = {
  demand_source?: string | null;
  forecast_run_id?: number | null;
  time_limit_s?: number | null;
  max_consecutive_days?: number | null;
  hours_deviation_enabled?: boolean | null;
  site_week_time_limit_s?: number | null;
  team_id?: number | null;
  label?: string | null;
};

export type TimeOffRequest = {
  id: number;
  employee_id: number;
  start_date: string;
  end_date: string;
  status: string;
  type?: string;
};

async function raw(method: string, path: string, body?: unknown, token?: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["X-CSRF-Token"] = token;
  const response = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined, credentials: "same-origin" });
  const text = await response.text();
  let data: unknown = undefined;
  if (text) { try { data = JSON.parse(text); } catch { data = text; } }
  if (response.ok) return { data, response };
  return { error: data, response };
}

function mutate<T>(run: (token: string) => Promise<{ data?: any; error?: unknown; response: Response }>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult((await run(token)) as any) as any);
}

function qs(params: Record<string, any>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const schedulesApi = {
  async list(params: Record<string, any> = {}): Promise<ApiResult<ScheduleList>> {
    return toResult((await raw("GET", `/api/v1/schedules${qs(params)}`)) as any) as any;
  },
  async get(id: number): Promise<ApiResult<Schedule>> {
    return toResult((await raw("GET", `/api/v1/schedules/${id}`)) as any) as any;
  },
  create(body: { site_id: number; week_start: string; notes?: string | null }): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", "/api/v1/schedules", body, token));
  },
  publish(id: number): Promise<ApiResult<Schedule>> {
    return withCsrf(async (token) => {
      const response = await fetch(`/api/v1/schedules/${id}/publish`, {
        method: "POST",
        headers: { "X-CSRF-Token": token, "Idempotency-Key": `publish-${id}-${Date.now()}` },
        credentials: "same-origin",
      });
      const text = await response.text();
      let data: unknown = undefined;
      if (text) { try { data = JSON.parse(text); } catch { data = text; } }
      if (response.ok) return toResult({ data, response } as any) as any;
      return toResult({ error: data, response } as any) as any;
    });
  },
  archive(id: number): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${id}/archive`, {}, token));
  },
  newVersion(id: number): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${id}/new-version`, {}, token));
  },
  submitApproval(id: number, note?: string | null): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${id}/submit-approval`, { note: note ?? null }, token));
  },
  approve(id: number, note?: string | null): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${id}/approve`, { note: note ?? null }, token));
  },
  rejectApproval(id: number, note?: string | null): Promise<ApiResult<Schedule>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${id}/reject-approval`, { note: note ?? null }, token));
  },
  bulkPublish(scheduleIds: number[]): Promise<ApiResult<{ published: Schedule[]; failed: Array<{ schedule_id: number; code: string; detail: string }> }>> {
    return mutate((token) => raw("POST", "/api/v1/schedules/bulk-publish", { schedule_ids: scheduleIds }, token));
  },
  async listAssignments(scheduleId: number): Promise<ApiResult<AssignmentList>> {
    return toResult((await raw("GET", `/api/v1/schedules/${scheduleId}/assignments`)) as any) as any;
  },
  addAssignment(scheduleId: number, body: { employee_id: number | null; shift_template_id: number; date: string; locked?: boolean; source?: string }): Promise<ApiResult<ScheduleAssignment>> {
    return mutate((token) => raw("POST", `/api/v1/schedules/${scheduleId}/assignments`, body, token));
  },
  updateAssignment(scheduleId: number, assignmentId: number, body: { employee_id?: number | null; shift_template_id?: number; date?: string; locked?: boolean; source?: string }): Promise<ApiResult<ScheduleAssignment>> {
    return mutate((token) => raw("PATCH", `/api/v1/schedules/${scheduleId}/assignments/${assignmentId}`, body, token));
  },
  removeAssignment(scheduleId: number, assignmentId: number): Promise<ApiResult<{ deleted: boolean; id: number }>> {
    return mutate((token) => raw("DELETE", `/api/v1/schedules/${scheduleId}/assignments/${assignmentId}`, undefined, token));
  },
  async meSchedule(params: Record<string, any> = {}): Promise<ApiResult<MeScheduleOut>> {
    return toResult((await raw("GET", `/api/v1/me/schedule${qs(params)}`)) as any) as any;
  },
  async listSolverRuns(params: Record<string, any> = {}): Promise<ApiResult<SolverRunList>> {
    return toResult((await raw("GET", `/api/v1/solver-runs${qs(params)}`)) as any) as any;
  },
  generate(scheduleId: number, body: SolverActionIn = {}): Promise<ApiResult<SolverRunCreateOut>> {
    return withCsrf(async (token) => {
      const response = await fetch(`/api/v1/schedules/${scheduleId}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token, "Idempotency-Key": `generate-${scheduleId}-${Date.now()}` },
        body: JSON.stringify(body),
        credentials: "same-origin",
      });
      const text = await response.text();
      let data: unknown = undefined;
      if (text) { try { data = JSON.parse(text); } catch { data = text; } }
      if (response.ok) return toResult({ data, response } as any) as any;
      return toResult({ error: data, response } as any) as any;
    });
  },
  reSolve(scheduleId: number, body: SolverActionIn = {}): Promise<ApiResult<SolverRunCreateOut>> {
    return withCsrf(async (token) => {
      const response = await fetch(`/api/v1/schedules/${scheduleId}/re-solve`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token, "Idempotency-Key": `resolve-${scheduleId}-${Date.now()}` },
        body: JSON.stringify(body),
        credentials: "same-origin",
      });
      const text = await response.text();
      let data: unknown = undefined;
      if (text) { try { data = JSON.parse(text); } catch { data = text; } }
      if (response.ok) return toResult({ data, response } as any) as any;
      return toResult({ error: data, response } as any) as any;
    });
  },
  whatIf(scheduleId: number, body: SolverActionIn = {}): Promise<ApiResult<WhatIfRunOut>> {
    return withCsrf(async (token) => {
      const response = await fetch(`/api/v1/schedules/${scheduleId}/what-if`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token, "Idempotency-Key": `whatif-${scheduleId}-${Date.now()}` },
        body: JSON.stringify(body),
        credentials: "same-origin",
      });
      const text = await response.text();
      let data: unknown = undefined;
      if (text) { try { data = JSON.parse(text); } catch { data = text; } }
      if (response.ok) return toResult({ data, response } as any) as any;
      return toResult({ error: data, response } as any) as any;
    });
  },
  async listTimeOffRequests(params: Record<string, any> = {}): Promise<ApiResult<{ items: TimeOffRequest[] }>> {
    return toResult((await raw("GET", `/api/v1/time-off-requests${qs(params)}`)) as any) as any;
  },
};
