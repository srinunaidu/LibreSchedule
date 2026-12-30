// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type OrgRow = Record<string, any>;
export type PageResp = { items: OrgRow[]; total: number; page: number; page_size: number };

async function raw(method: string, path: string, body?: unknown, token?: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["X-CSRF-Token"] = token;
  const response = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined, credentials: "same-origin" });
  let data: unknown = undefined;
  const text = await response.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (response.ok) return { data, response };
  return { error: data, response };
}

function mutate<T>(run: (token: string) => Promise<{ data?: any; error?: unknown; response: Response }>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult(await run(token)) as any);
}

function qs(params: Record<string, any>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const orgApi = {
  async list(resource: string, params: Record<string, any>): Promise<ApiResult<PageResp>> {
    return toResult(await raw("GET", `/api/v1/org/${resource}${qs(params)}`)) as any;
  },
  async get(resource: string, id: number): Promise<ApiResult<OrgRow>> {
    return toResult(await raw("GET", `/api/v1/org/${resource}/${id}`)) as any;
  },
  create(resource: string, body: any): Promise<ApiResult<OrgRow>> {
    return mutate((token) => raw("POST", `/api/v1/org/${resource}`, body, token));
  },
  update(resource: string, id: number, body: any): Promise<ApiResult<OrgRow>> {
    return mutate((token) => raw("PATCH", `/api/v1/org/${resource}/${id}`, body, token));
  },
  archive(resource: string, id: number): Promise<ApiResult<OrgRow>> {
    return mutate((token) => raw("POST", `/api/v1/org/${resource}/${id}/archive`, undefined, token));
  },
  restore(resource: string, id: number): Promise<ApiResult<OrgRow>> {
    return mutate((token) => raw("POST", `/api/v1/org/${resource}/${id}/restore`, undefined, token));
  },
  async listSlots(patternId: number): Promise<ApiResult<OrgRow[]>> {
    return toResult(await raw("GET", `/api/v1/org/shift-patterns/${patternId}/slots`)) as any;
  },
  replaceSlots(patternId: number, slots: any[]): Promise<ApiResult<OrgRow[]>> {
    return mutate((token) => raw("PUT", `/api/v1/org/shift-patterns/${patternId}/slots`, { slots }, token));
  },
};
