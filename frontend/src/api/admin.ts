// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

type Raw<T> = { data?: T; error?: unknown; response: Response };

async function raw(
  method: string,
  path: string,
  body?: unknown,
  token?: string,
): Promise<Raw<any>> {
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

function mutate<T>(method: string, path: string, body?: unknown): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult((await raw(method, path, body, token)) as any) as any);
}

export type AdminOverview = {
  users_active: number;
  employees: number;
  sites: number;
  published_schedules: number;
  open_shifts: number;
  failed_jobs: number;
  queued_jobs: number;
  running_jobs: number;
  last_backup: Record<string, unknown> | null;
  checked_at: string;
};

export type DataQuality = {
  employees_without_team: number;
  employees_without_skills: number;
  employees_without_availability: number;
  employees_without_pattern: number;
  sites_without_teams: number;
  sites_without_shift_blocks: number;
  missing_demand_days_next_2_weeks: number;
  stale_draft_schedules: number;
  failed_jobs: number;
  checked_at: string;
};

export type AdminJob = {
  id: number;
  kind: string;
  status: string;
  progress_pct: number;
  progress_message: string | null;
  error: string | null;
  attempts: number;
  max_attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type Announcement = {
  id: number;
  title: string;
  body: string;
  severity: "info" | "warning" | "critical";
  audience_role: string | null;
  site_id: number | null;
  team_id: number | null;
  starts_at: string | null;
  ends_at: string | null;
  created_by: number | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export type RuntimeSettings = {
  maintenance_mode: boolean;
  maintenance_message: string | null;
  imports_enabled: boolean;
  portal_updates_enabled: boolean;
  swaps_enabled: boolean;
  reports_export_enabled: boolean;
};

export type AdminSession = {
  id: number;
  user_id: number;
  user_email: string;
  role_code: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  revoked_at: string | null;
  ip: string | null;
  user_agent: string | null;
  active: boolean;
};

export const EXPORT_TYPES = [
  "sites",
  "teams",
  "job_roles",
  "skills",
  "shift_blocks",
  "shift_templates",
  "shift_patterns",
  "pattern_slots",
  "holidays",
  "employees",
  "employee_skills",
  "pattern_assignments",
  "availability",
  "time_off",
  "demand_history",
  "users",
] as const;

export const adminApi = {
  async meAnnouncements(): Promise<ApiResult<Announcement[]>> {
    return toResult((await raw("GET", "/api/v1/me/announcements")) as any) as any;
  },
  async overview(): Promise<ApiResult<AdminOverview>> {
    return toResult((await raw("GET", "/api/v1/admin/overview")) as any) as any;
  },
  async dataQuality(): Promise<ApiResult<DataQuality>> {
    return toResult((await raw("GET", "/api/v1/admin/data-quality")) as any) as any;
  },
  async listJobs(params?: { status?: string; kind?: string }): Promise<ApiResult<{ items: AdminJob[]; total: number }>> {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.kind) q.set("kind", params.kind);
    const suffix = q.toString() ? `?${q.toString()}` : "";
    return toResult((await raw("GET", `/api/v1/admin/jobs${suffix}`)) as any) as any;
  },
  retryJob(id: number): Promise<ApiResult<AdminJob>> {
    return mutate("POST", `/api/v1/admin/jobs/${id}/retry`, {});
  },
  cancelJob(id: number): Promise<ApiResult<AdminJob>> {
    return mutate("POST", `/api/v1/admin/jobs/${id}/cancel`, {});
  },
  async listAnnouncements(includeArchived = false): Promise<ApiResult<{ items: Announcement[]; total: number }>> {
    return toResult(
      (await raw("GET", `/api/v1/admin/announcements?include_archived=${includeArchived}`)) as any,
    ) as any;
  },
  createAnnouncement(body: {
    title: string;
    body: string;
    severity: string;
    audience_role: string | null;
    starts_at?: string | null;
    ends_at?: string | null;
    site_id?: number | null;
    team_id?: number | null;
  }): Promise<ApiResult<Announcement>> {
    return mutate("POST", "/api/v1/admin/announcements", body);
  },
  archiveAnnouncement(id: number): Promise<ApiResult<Announcement>> {
    return mutate("POST", `/api/v1/admin/announcements/${id}/archive`, {});
  },
  async runtime(): Promise<ApiResult<RuntimeSettings>> {
    return toResult((await raw("GET", "/api/v1/admin/runtime")) as any) as any;
  },
  updateRuntime(value: RuntimeSettings): Promise<ApiResult<RuntimeSettings>> {
    return mutate("PUT", "/api/v1/admin/runtime", { value });
  },
  async listSessions(params?: { active_only?: boolean }): Promise<ApiResult<{ items: AdminSession[]; total: number }>> {
    const active = params?.active_only ?? true;
    return toResult(
      (await raw("GET", `/api/v1/admin/sessions?active_only=${active}`)) as any,
    ) as any;
  },
  revokeSession(id: number): Promise<ApiResult<{ revoked: boolean; id: number }>> {
    return mutate("POST", `/api/v1/admin/sessions/${id}/revoke`, {});
  },
  revokeUserSessions(userId: number): Promise<ApiResult<{ user_id: number; revoked: number }>> {
    return mutate("POST", `/api/v1/admin/users/${userId}/revoke-sessions`, {});
  },
  unlockUser(userId: number): Promise<ApiResult<{ user_id: number; unlocked: boolean }>> {
    return mutate("POST", `/api/v1/admin/users/${userId}/unlock`, {});
  },
  bulkUserActions(body: {
    user_ids: number[];
    action: "activate" | "deactivate" | "set_role";
    role_code?: string;
  }): Promise<ApiResult<{ action: string; results: Array<{ user_id: number; ok: boolean; error: string | null }> }>> {
    return mutate("POST", "/api/v1/users/bulk-actions", body);
  },
  async getUserScopes(userId: number): Promise<ApiResult<{ user_id: number; site_ids: number[]; team_ids: number[] }>> {
    return toResult((await raw("GET", `/api/v1/users/${userId}/scopes`)) as any) as any;
  },
  updateUserScopes(
    userId: number,
    body: { site_ids: number[]; team_ids: number[] },
  ): Promise<ApiResult<{ user_id: number; site_ids: number[]; team_ids: number[] }>> {
    return mutate("PUT", `/api/v1/users/${userId}/scopes`, body);
  },
  exportUrl(type: string, format: "csv" | "xlsx"): string {
    return `/api/v1/admin/exports/${encodeURIComponent(type)}?format=${format}`;
  },
};
