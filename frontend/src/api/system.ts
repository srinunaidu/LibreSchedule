// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type UpdateCheck = {
  enabled: boolean;
  repo: string | null;
  latest: string | null;
  current: string | null;
  checked_at: string | null;
  compare_url: string | null;
  status: string;
  last_error: string | null;
};

export type ReleaseNotes = {
  repo: string | null;
  tag: string | null;
  name: string | null;
  body: string | null;
  html_url: string | null;
  published_at: string | null;
  status: string;
  error: string | null;
};

export type UpdateApplyJob = {
  id: number;
  kind: string;
  status: string;
  progress_pct: number;
  progress_message: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  attempts: number;
  max_attempts: number;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type SystemStatus = {
  version: string;
  git_sha: string | null;
  db: { reachable: boolean; migration_current: string | null; migration_head: string | null; at_head: boolean | null };
  worker: { last_heartbeat_at: string | null; age_seconds: number | null; healthy: boolean };
  queue: { queued: number; running: number; failed: number; cancelled: number; succeeded: number };
  last_backup: { id: string | null; created_at: string | null; checksum_status: string | null } | null;
  update_check: UpdateCheck;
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

export const systemApi = {
  async status(): Promise<ApiResult<SystemStatus>> {
    return toResult((await raw("GET", "/api/v1/system/status")) as any) as any;
  },
  async updateCheck(): Promise<ApiResult<UpdateCheck>> {
    return toResult((await raw("GET", "/api/v1/system/update-check")) as any) as any;
  },
  runUpdateCheck(): Promise<ApiResult<{ id: number; status: string; kind: string }>> {
    return withCsrf(async (token) => toResult((await raw("POST", "/api/v1/system/update-check", undefined, token)) as any) as any);
  },
  async releaseNotes(): Promise<ApiResult<ReleaseNotes>> {
    return toResult((await raw("GET", "/api/v1/system/update/release-notes")) as any) as any;
  },
  async updateApplyLatest(): Promise<ApiResult<UpdateApplyJob | null>> {
    return toResult((await raw("GET", "/api/v1/system/update/apply/latest")) as any) as any;
  },
  runUpdateApply(): Promise<ApiResult<UpdateApplyJob>> {
    return withCsrf(async (token) =>
      toResult((await raw("POST", "/api/v1/system/update/apply", undefined, token)) as any) as any
    );
  },
};
