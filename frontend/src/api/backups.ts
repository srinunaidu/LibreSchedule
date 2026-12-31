// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type BackupFile = { name: string; size_bytes: number | null; sha256: string | null };
export type BackupRow = {
  id: string;
  created_at: string | null;
  app_version: string | null;
  db_revision: string | null;
  checksum_status: string;
  total_size_bytes: number;
  files: BackupFile[];
  row_counts: Record<string, any>;
};
export type BackupList = { items: BackupRow[] };
export type JobOut = { id: number; kind: string; status: string; [k: string]: any };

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

export const backupsApi = {
  async list(): Promise<ApiResult<BackupList>> {
    return toResult((await raw("GET", "/api/v1/backups")) as any) as any;
  },
  create(): Promise<ApiResult<JobOut>> {
    return withCsrf(async (token) => toResult((await raw("POST", "/api/v1/backups", undefined, token)) as any) as any);
  },
  downloadUrl(backupId: string, file: string): string {
    return `/api/v1/backups/${encodeURIComponent(backupId)}/download?file=${encodeURIComponent(file)}`;
  },
};
