// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type Row = Record<string, any>;
export type PageResp = { items: Row[]; total: number; page: number; page_size: number };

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

export const workforceApi = {
  async listEmployees(params: Record<string, any>): Promise<ApiResult<PageResp>> {
    return toResult(await raw("GET", `/api/v1/employees${qs(params)}`)) as any;
  },
  async getEmployee(id: number): Promise<ApiResult<Row>> {
    return toResult(await raw("GET", `/api/v1/employees/${id}`)) as any;
  },
  createEmployee(body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", "/api/v1/employees", body, token));
  },
  updateEmployee(id: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/employees/${id}`, body, token));
  },
  archiveEmployee(id: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", `/api/v1/employees/${id}/archive`, undefined, token));
  },
  restoreEmployee(id: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", `/api/v1/employees/${id}/restore`, undefined, token));
  },
  async listSkills(employeeId: number): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", `/api/v1/employees/${employeeId}/skills`)) as any;
  },
  upsertSkill(employeeId: number, skillId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PUT", `/api/v1/employees/${employeeId}/skills/${skillId}`, body, token));
  },
  deleteSkill(employeeId: number, skillId: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("DELETE", `/api/v1/employees/${employeeId}/skills/${skillId}`, undefined, token));
  },
  async listAssignments(employeeId: number): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", `/api/v1/employees/${employeeId}/pattern-assignments`)) as any;
  },
  createAssignment(body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", "/api/v1/pattern-assignments", body, token));
  },
  updateAssignment(id: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/pattern-assignments/${id}`, body, token));
  },
};
