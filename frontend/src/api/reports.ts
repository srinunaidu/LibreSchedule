// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { toResult, type ApiResult } from "./problems";
import { withCsrf } from "./csrf";

export type ReportKind = "coverage" | "fill-rate" | "absences" | "hours" | "scheduled-vs-actual";

export type ReportFilters = {
  site_id: number;
  team_id?: number;
  date_from: string;
  date_to: string;
  page?: number;
  page_size?: number;
};

export type ReportResponse<T = Record<string, unknown>> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  summary: Record<string, unknown>;
  definition?: string | null;
};

function qs(params: Record<string, any>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

async function rawGet(path: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const response = await fetch(path, { method: "GET", credentials: "same-origin" });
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

export type ReportRun = {
  id: number;
  job_id: number | null;
  kind: string;
  filters: Record<string, unknown>;
  status: string;
  row_count: number | null;
  sha256: string | null;
  file_name: string | null;
  content_type: string;
  error: string | null;
  created_by: number | null;
  created_at: string | null;
  completed_at: string | null;
};

export type ReportRunList = { items: ReportRun[]; total: number; limit: number; offset: number };

export type AnalyticsSiteRow = {
  site_id: number;
  site_code: string;
  site_name: string;
  employees: number;
  teams: number;
  published_schedules: number;
  assignments: number;
  assigned_shifts: number;
  open_shifts: number;
  fill_rate_pct: number | null;
  scheduled_hours: number;
  overtime_hours: number;
  absence_days: number;
};

export type AnalyticsOverview = {
  date_from: string;
  date_to: string;
  generated_at: string;
  items: AnalyticsSiteRow[];
  totals: Record<string, number | null>;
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

export const reportsApi = {
  get<T = Record<string, unknown>>(kind: ReportKind, filters: ReportFilters): Promise<ApiResult<ReportResponse<T>>> {
    const path = `/api/v1/reports/${kind}${qs(filters as any)}`;
    return rawGet(path).then((r) => toResult(r as any) as any);
  },

  async exportCsv(
    kind: ReportKind,
    filters: Omit<ReportFilters, "page" | "page_size">,
    format: "csv" | "xlsx" = "csv",
  ): Promise<void> {
    const path = `/api/v1/reports/${kind}/export${qs({ ...filters, format } as any)}`;
    const res = await fetch(path, { method: "GET", credentials: "same-origin" });
    if (!res.ok) {
      const text = await res.text();
      let msg = "Export failed";
      try {
        const j = JSON.parse(text);
        msg = j.detail || j.message || msg;
      } catch {
        /* ignore */
      }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const cd = res.headers.get("content-disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    a.download = m?.[1] || `report-${kind}.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  async listRuns(limit = 20, offset = 0, kind?: string): Promise<ApiResult<ReportRunList>> {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (kind) q.set("kind", kind);
    return toResult((await raw("GET", `/api/v1/reports/runs?${q.toString()}`)) as any) as any;
  },

  enqueueRun(
    kind: ReportKind,
    filters: Omit<ReportFilters, "page" | "page_size">,
    format: "csv" | "xlsx" = "csv",
  ): Promise<ApiResult<ReportRun>> {
    return withCsrf(async (token) => {
      const path = `/api/v1/reports/${kind}/runs${qs({ ...filters, format } as any)}`;
      return toResult((await raw("POST", path, undefined, token)) as any) as any;
    });
  },

  async analyticsOverview(
    dateFrom?: string,
    dateTo?: string,
  ): Promise<ApiResult<AnalyticsOverview>> {
    const path = `/api/v1/reports/analytics/overview${qs({ date_from: dateFrom, date_to: dateTo } as any)}`;
    return toResult((await rawGet(path)) as any) as any;
  },

  async downloadRun(runId: number): Promise<void> {
    const res = await fetch(`/api/v1/reports/runs/${runId}/download`, { method: "GET", credentials: "same-origin" });
    if (!res.ok) {
      const text = await res.text();
      let msg = "Download failed";
      try { const j = JSON.parse(text); msg = j.detail || j.message || msg; } catch { /* ignore */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const cd = res.headers.get("content-disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    a.download = m?.[1] || `report-run-${runId}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
