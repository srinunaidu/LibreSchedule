// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type JobSchedule = {
  id: number;
  name: string;
  kind: string;
  schedule_type: "cron" | "interval";
  cron_expr: string | null;
  interval_minutes: number | null;
  timezone: string;
  payload: Record<string, any>;
  misfire_policy: "skip" | "run_once";
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_dispatched_slot: string | null;
  last_job_id: number | null;
  last_status: string | null;
  last_error: string | null;
  created_by: number | null;
  created_at: string;
  updated_at: string;
};

export type JobScheduleList = { items: JobSchedule[]; total: number; limit: number; offset: number };
export type JobOut = { id: number; kind: string; status: string; [k: string]: any };

export type JobScheduleCreate = {
  name: string;
  kind: string;
  schedule_type: "cron" | "interval";
  cron_expr?: string | null;
  interval_minutes?: number | null;
  timezone?: string;
  payload?: Record<string, any>;
  misfire_policy?: "skip" | "run_once";
  enabled?: boolean;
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

export const jobSchedulesApi = {
  async list(limit = 50, offset = 0): Promise<ApiResult<JobScheduleList>> {
    return toResult((await raw("GET", `/api/v1/job-schedules?limit=${limit}&offset=${offset}`)) as any) as any;
  },
  create(body: JobScheduleCreate): Promise<ApiResult<JobSchedule>> {
    return withCsrf(async (token) => toResult((await raw("POST", "/api/v1/job-schedules", body, token)) as any) as any);
  },
  update(id: number, body: Partial<JobScheduleCreate>): Promise<ApiResult<JobSchedule>> {
    return withCsrf(async (token) => toResult((await raw("PATCH", `/api/v1/job-schedules/${id}`, body, token)) as any) as any);
  },
  remove(id: number): Promise<ApiResult<void>> {
    return withCsrf(async (token) => toResult((await raw("DELETE", `/api/v1/job-schedules/${id}`, undefined, token)) as any) as any);
  },
  runNow(id: number): Promise<ApiResult<JobOut>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/job-schedules/${id}/run-now`, undefined, token)) as any) as any);
  },
};
