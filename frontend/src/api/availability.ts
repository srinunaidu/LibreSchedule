// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type Row = Record<string, any>;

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

export const availabilityApi = {
  async listRules(employeeId: number): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", `/api/v1/employees/${employeeId}/availability-rules`)) as any;
  },
  createRule(employeeId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", `/api/v1/employees/${employeeId}/availability-rules`, body, token));
  },
  updateRule(employeeId: number, ruleId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/employees/${employeeId}/availability-rules/${ruleId}`, body, token));
  },
  deleteRule(employeeId: number, ruleId: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("DELETE", `/api/v1/employees/${employeeId}/availability-rules/${ruleId}`, undefined, token));
  },
  async listOverrides(employeeId: number): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", `/api/v1/employees/${employeeId}/availability-overrides`)) as any;
  },
  createOverride(employeeId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", `/api/v1/employees/${employeeId}/availability-overrides`, body, token));
  },
  updateOverride(employeeId: number, overrideId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/employees/${employeeId}/availability-overrides/${overrideId}`, body, token));
  },
  deleteOverride(employeeId: number, overrideId: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("DELETE", `/api/v1/employees/${employeeId}/availability-overrides/${overrideId}`, undefined, token));
  },

  // self
  async listMyRules(): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", "/api/v1/me/availability/rules")) as any;
  },
  createMyRule(body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", "/api/v1/me/availability/rules", body, token));
  },
  updateMyRule(ruleId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/me/availability/rules/${ruleId}`, body, token));
  },
  deleteMyRule(ruleId: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("DELETE", `/api/v1/me/availability/rules/${ruleId}`, undefined, token));
  },
  async listMyOverrides(): Promise<ApiResult<Row[]>> {
    return toResult(await raw("GET", "/api/v1/me/availability/overrides")) as any;
  },
  createMyOverride(body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("POST", "/api/v1/me/availability/overrides", body, token));
  },
  updateMyOverride(overrideId: number, body: any): Promise<ApiResult<Row>> {
    return mutate((token) => raw("PATCH", `/api/v1/me/availability/overrides/${overrideId}`, body, token));
  },
  deleteMyOverride(overrideId: number): Promise<ApiResult<Row>> {
    return mutate((token) => raw("DELETE", `/api/v1/me/availability/overrides/${overrideId}`, undefined, token));
  },
};
