// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type DemandRow = {
  id: number;
  team_id: number;
  job_role_id: number;
  shift_block_id: number;
  date: string;
  required_headcount: number;
  source: string;
  updated_by: number | null;
  updated_at: string;
};

export type DemandPage = { items: DemandRow[]; total: number; page: number; page_size: number };

export type DemandUpsertResult = {
  item: DemandRow;
  created: boolean;
  updated: boolean;
  skipped: boolean;
};

export type DemandBulkResult = {
  created: number;
  updated: number;
  skipped: number;
  total: number;
};

export type DemandCopyWeekResult = DemandBulkResult & {
  source_week_start: string;
  target_week_start: string;
};

export type DemandIntervalRow = {
  id: number;
  team_id: number;
  job_role_id: number;
  shift_block_id: number;
  date: string;
  interval_start_minutes: number;
  required_headcount: number;
  source: string;
  updated_by: number | null;
  updated_at: string;
};

export type DemandIntervalPage = { items: DemandIntervalRow[]; total: number; page: number; page_size: number };

export type DemandGenerateResult = DemandBulkResult & {
  site_id: number;
  team_id: number;
  date_from: string;
  date_to: string;
  interval_minutes: number;
  source_rows: number;
  generated_rows: number;
  skipped_no_window: Array<Record<string, unknown>>;
  dry_run: boolean;
};

export type DemandTemplateRow = {
  id: number;
  day_of_week: number;
  job_role_id: number;
  shift_block_id: number;
  interval_start_minutes: number | null;
  required_headcount: number;
};

export type DemandTemplate = {
  id: number;
  site_id: number;
  team_id: number;
  name: string;
  active: boolean;
  created_by: number | null;
  updated_at: string;
  rows: DemandTemplateRow[];
};

export type DemandTemplatePage = { items: DemandTemplate[]; total: number; page: number; page_size: number };

export type DemandTemplateApplyResult = {
  template_id: number;
  date_from: string;
  date_to: string;
  dry_run: boolean;
  created: number;
  updated: number;
  skipped: number;
  total: number;
  daily_rows: number;
  interval_rows: number;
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

function mutate<T>(
  run: (token: string) => Promise<{ data?: any; error?: unknown; response: Response }>,
): Promise<ApiResult<T>> {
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

export const demandApi = {
  async list(params: Record<string, any>): Promise<ApiResult<DemandPage>> {
    return toResult((await raw("GET", `/api/v1/demand${qs(params)}`)) as any) as any;
  },
  upsert(body: {
    team_id: number;
    job_role_id: number;
    shift_block_id: number;
    date: string;
    required_headcount: number;
  }): Promise<ApiResult<DemandUpsertResult>> {
    return mutate((token) => raw("POST", "/api/v1/demand/upsert", body, token));
  },
  bulkUpsert(body: {
    site_id?: number;
    items: Array<{
      team_id: number;
      job_role_id: number;
      shift_block_id: number;
      date: string;
      required_headcount: number;
    }>;
  }): Promise<ApiResult<DemandBulkResult>> {
    return mutate((token) => raw("POST", "/api/v1/demand/bulk-upsert", body, token));
  },
  copyWeek(body: {
    site_id: number;
    team_id: number;
    source_week_start: string;
    target_week_start: string;
  }): Promise<ApiResult<DemandCopyWeekResult>> {
    return mutate((token) => raw("POST", "/api/v1/demand/copy-week", body, token));
  },
  update(id: number, body: { required_headcount: number }): Promise<ApiResult<DemandRow>> {
    return mutate((token) => raw("PATCH", `/api/v1/demand/${id}`, body, token));
  },
  remove(id: number): Promise<ApiResult<{ ok: boolean }>> {
    return mutate((token) => raw("DELETE", `/api/v1/demand/${id}`, undefined, token));
  },
  async listIntervals(params: Record<string, any>): Promise<ApiResult<DemandIntervalPage>> {
    return toResult((await raw("GET", `/api/v1/demand/intervals${qs(params)}`)) as any) as any;
  },
  bulkUpsertIntervals(body: {
    site_id?: number;
    items: Array<{
      team_id: number;
      job_role_id: number;
      shift_block_id: number;
      date: string;
      interval_start_minutes: number;
      required_headcount: number;
    }>;
  }): Promise<ApiResult<DemandBulkResult>> {
    return mutate((token) => raw("POST", "/api/v1/demand/intervals/bulk-upsert", body, token));
  },
  generateIntervals(body: {
    site_id: number;
    team_id: number;
    date_from: string;
    date_to: string;
    interval_minutes: number;
    source: "daily";
    dry_run: boolean;
  }): Promise<ApiResult<DemandGenerateResult>> {
    return mutate((token) => raw("POST", "/api/v1/demand/generate", body, token));
  },
  async listTemplates(params: Record<string, any>): Promise<ApiResult<DemandTemplatePage>> {
    return toResult((await raw("GET", `/api/v1/demand/templates${qs(params)}`)) as any) as any;
  },
  createTemplate(body: {
    site_id: number;
    team_id: number;
    name: string;
    rows: Array<{
      day_of_week: number;
      job_role_id: number;
      shift_block_id: number;
      interval_start_minutes: number | null;
      required_headcount: number;
    }>;
  }): Promise<ApiResult<DemandTemplate>> {
    return mutate((token) => raw("POST", "/api/v1/demand/templates", body, token));
  },
  updateTemplate(id: number, body: {
    name?: string;
    active?: boolean;
    rows?: Array<{
      day_of_week: number;
      job_role_id: number;
      shift_block_id: number;
      interval_start_minutes: number | null;
      required_headcount: number;
    }>;
  }): Promise<ApiResult<DemandTemplate>> {
    return mutate((token) => raw("PUT", `/api/v1/demand/templates/${id}`, body, token));
  },
  archiveTemplate(id: number): Promise<ApiResult<DemandTemplate>> {
    return mutate((token) => raw("POST", `/api/v1/demand/templates/${id}/archive`, {}, token));
  },
  applyTemplate(id: number, body: { date_from: string; date_to: string; dry_run: boolean }): Promise<ApiResult<DemandTemplateApplyResult>> {
    return mutate((token) => raw("POST", `/api/v1/demand/templates/${id}/apply`, body, token));
  },
};
