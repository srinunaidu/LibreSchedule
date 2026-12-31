// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type ImportBatch = {
  id: number;
  type: string | null;
  status: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  row_count: number;
  valid_count: number;
  error_count: number;
  warning_count: number;
  mapping?: { columns?: Record<string, string>; headers?: string[] } | null;
  options?: Record<string, any> | null;
  validate_job_id?: number | null;
  dry_run_job_id?: number | null;
  commit_job_id?: number | null;
  result?: any;
  created_at?: string;
  validated_at?: string | null;
  dry_run_at?: string | null;
  committed_at?: string | null;
};
export type ImportBatchList = { items: ImportBatch[]; total: number; page: number; page_size: number };
export type ImportRow = { id: number; batch_id: number; row_number: number; raw?: any; normalized?: any; status: string; action?: string | null; errors?: any[] | null };
export type ImportRowList = { items: ImportRow[]; total: number; page: number; page_size: number };
export type UploadResponse = { batch: ImportBatch; duplicate_of?: ImportBatch | null; warning?: string | null };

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

async function rawForm(method: string, path: string, form: FormData, token?: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const headers: Record<string, string> = {};
  if (token) headers["X-CSRF-Token"] = token;
  const response = await fetch(path, { method, headers, body: form, credentials: "same-origin" });
  const text = await response.text();
  let data: unknown = undefined;
  if (text) { try { data = JSON.parse(text); } catch { data = text; } }
  if (response.ok) return { data, response };
  return { error: data, response };
}

export const importsApi = {
  list(params?: { type?: string; status?: string; page?: number }): Promise<ApiResult<ImportBatchList>> {
    const q = new URLSearchParams();
    if (params?.type) q.set("type", params.type);
    if (params?.status) q.set("status", params.status);
    if (params?.page) q.set("page", String(params.page));
    const qs = q.toString();
    return raw("GET", `/api/v1/imports${qs ? `?${qs}` : ""}`).then((r) => toResult(r as any) as any);
  },
  get(id: number): Promise<ApiResult<ImportBatch>> {
    return raw("GET", `/api/v1/imports/${id}`).then((r) => toResult(r as any) as any);
  },
  upload(file: File): Promise<ApiResult<UploadResponse>> {
    return withCsrf(async (token) => {
      const form = new FormData();
      form.append("file", file);
      return toResult((await rawForm("POST", "/api/v1/imports/uploads", form, token)) as any) as any;
    });
  },
  setType(id: number, body: { type: string; confirm_duplicate?: boolean }): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/imports/${id}/type`, body, token)) as any) as any);
  },
  setMapping(id: number, mapping: Record<string, string>): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/imports/${id}/mapping`, { mapping }, token)) as any) as any);
  },
  validate(id: number): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/imports/${id}/validate`, undefined, token)) as any) as any);
  },
  dryRun(id: number): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/imports/${id}/dry-run`, undefined, token)) as any) as any);
  },
  commit(id: number, body: { confirm: boolean; allow_partial: boolean; idempotency_key: string }): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => {
      const headers: Record<string, string> = { "Content-Type": "application/json", "X-CSRF-Token": token, "Idempotency-Key": body.idempotency_key };
      const response = await fetch(`/api/v1/imports/${id}/commit`, { method: "POST", headers, body: JSON.stringify(body), credentials: "same-origin" });
      const text = await response.text();
      let data: unknown = undefined;
      if (text) { try { data = JSON.parse(text); } catch { data = text; } }
      if (response.ok) return toResult({ data, response } as any) as any;
      return toResult({ error: data, response } as any) as any;
    });
  },
  cancel(id: number): Promise<ApiResult<ImportBatch>> {
    return withCsrf(async (token) => toResult((await raw("POST", `/api/v1/imports/${id}/cancel`, undefined, token)) as any) as any);
  },
  rows(id: number, status?: string): Promise<ApiResult<ImportRowList>> {
    const q = status ? `?status=${encodeURIComponent(status)}` : "";
    return raw("GET", `/api/v1/imports/${id}/rows${q}`).then((r) => toResult(r as any) as any);
  },
  errorsCsvUrl(id: number): string {
    return `/api/v1/imports/${id}/errors.csv`;
  },
  originalUrl(id: number): string {
    return `/api/v1/imports/${id}/file`;
  },
  templateUrl(type: string, format: "csv" | "xlsx"): string {
    return `/api/v1/imports/templates/${encodeURIComponent(type)}?format=${format}`;
  },
};

export const IMPORT_TYPES = [
  "sites","teams","job_roles","skills","shift_blocks","shift_templates","shift_patterns","pattern_slots",
  "employees","employee_skills","pattern_assignments","availability","time_off","demand_history","attendance","users",
] as const;
