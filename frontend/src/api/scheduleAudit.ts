// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type ScheduleAuditEntry = {
  id: number;
  created_at: string;
  schedule_id: number | null;
  site_id: number | null;
  week_start: string | null;
  assignment_id: number | null;
  edit_date: string | null;
  action: string;
  reason: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  actor_user_id: number | null;
  actor_role: string | null;
  actor_email: string | null;
  ip: string | null;
  user_agent: string | null;
  request_id: string | null;
};

export type ScheduleAuditPage = {
  items: ScheduleAuditEntry[];
  total: number;
  page: number;
  page_size: number;
};

export type ScheduleAuditVerify = {
  valid: boolean;
  total: number;
  hashed_entries: number;
  legacy_unhashed: number;
  broken_at_id: number | null;
  reason: string | null;
  last_hash: string;
  checked_at: string;
};

export type ScheduleAuditRollbackOut = {
  rolled_back_audit_id: number;
  schedule_id: number;
  original_action: string;
  action: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
};

export type ScheduleAuditFilters = {
  page?: number;
  page_size?: number;
  schedule_id?: number;
  site_id?: number;
  week_start?: string;
  action?: string;
  actor_user_id?: number;
  edit_date_from?: string;
  edit_date_to?: string;
};

async function raw(
  method: string,
  path: string,
  body?: unknown,
  token?: string,
): Promise<{ data?: any; error?: unknown; response: Response }> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["X-CSRF-Token"] = token;
  const response = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  const text = await response.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (response.ok) return { data, response };
  return { error: data, response };
}

export function scheduleAuditQuery(filters: ScheduleAuditFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const q = params.toString();
  return q ? `?${q}` : "";
}

export const scheduleAuditApi = {
  async list(
    filters: ScheduleAuditFilters,
  ): Promise<ApiResult<ScheduleAuditPage>> {
    return toResult(
      (await raw("GET", `/api/v1/admin/schedule-audit${scheduleAuditQuery(filters)}`)) as any,
    ) as any;
  },
  exportUrl(filters: ScheduleAuditFilters): string {
    const rest: ScheduleAuditFilters = { ...filters };
    delete rest.page;
    delete rest.page_size;
    return `/api/v1/admin/schedule-audit/export${scheduleAuditQuery(rest)}`;
  },
  async verify(): Promise<ApiResult<ScheduleAuditVerify>> {
    return toResult((await raw("GET", "/api/v1/admin/schedule-audit/verify")) as any) as any;
  },
  rollback(
    auditId: number,
    body: { reason?: string | null },
  ): Promise<ApiResult<ScheduleAuditRollbackOut>> {
    return withCsrf(async (token) =>
      toResult(
        (await raw("POST", `/api/v1/admin/schedule-audit/${auditId}/rollback`, body, token)) as any,
      ) as any,
    );
  },
};
