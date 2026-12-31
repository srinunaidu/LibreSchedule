// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { toResult, type ApiResult } from "./problems";

export type AuditRow = {
  id: number;
  at: string;
  actor_user_id: number | null;
  actor_role: string | null;
  action: string;
  resource_type: string;
  resource_id: number | null;
  before: Record<string, any> | null;
  after: Record<string, any> | null;
  ip: string | null;
  user_agent: string | null;
  request_id: string | null;
};

export type AuditPage = { items: AuditRow[]; total: number; page: number; page_size: number };

export type AuditFilters = {
  page?: number;
  page_size?: number;
  actor_user_id?: string;
  action?: string;
  resource_type?: string;
  resource_id?: string;
  from?: string;
  to?: string;
};

function qs(filters: AuditFilters): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) {
    if (v !== undefined && v !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

async function raw(path: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const response = await fetch(path, { credentials: "same-origin" });
  const text = await response.text();
  let data: unknown = undefined;
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (response.ok) return { data, response };
  return { error: data, response };
}

export const auditApi = {
  async list(filters: AuditFilters = {}): Promise<ApiResult<AuditPage>> {
    return toResult((await raw(`/api/v1/audit${qs(filters)}`)) as any) as any;
  },
  async exportCsv(filters: Omit<AuditFilters, "page" | "page_size"> = {}): Promise<ApiResult<Blob>> {
    const response = await fetch(`/api/v1/audit/export${qs(filters)}`, { credentials: "same-origin" });
    if (!response.ok) {
      const text = await response.text();
      let err: unknown = text;
      try { err = JSON.parse(text); } catch { /* ignore */ }
      const detail =
        typeof err === "object" && err !== null && "detail" in err && typeof (err as { detail?: unknown }).detail === "string"
          ? String((err as { detail?: unknown }).detail)
          : "Export failed.";
      return { ok: false, error: { type: "about:blank", title: "Error", status: response.status, code: "http_error", detail }, status: response.status, retryAfter: null };
    }
    return { ok: true, data: await response.blob(), status: response.status };
  },
};
