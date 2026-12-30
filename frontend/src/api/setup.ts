// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type SetupStatus = { configured: boolean; setup_completed: boolean; has_sites: boolean };
export type ApplySummary = {
  created: number; updated: number; skipped: number;
  errors: Array<{ field?: string; code?: string; message?: string }>;
  warnings?: Array<{ field?: string; code?: string; message?: string }>;
  sha256: string; dry_run?: boolean;
};
export type PresetMeta = { code: string; name: string; description: string; version?: string | null };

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
function mutate<T>(run: (token: string) => Promise<{ data?: any; error?: unknown; response: Response }>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult((await run(token)) as any) as any);
}

export const setupApi = {
  async status(): Promise<ApiResult<SetupStatus>> { return toResult((await raw("GET", "/api/v1/setup/status")) as any) as any; },
  async presets(): Promise<ApiResult<{ items: PresetMeta[] }>> { return toResult((await raw("GET", "/api/v1/setup/presets")) as any) as any; },
  async preset(code: string): Promise<ApiResult<any>> { return toResult((await raw("GET", `/api/v1/setup/presets/${encodeURIComponent(code)}`)) as any) as any; },
  async exportConfig(): Promise<ApiResult<any>> { return toResult((await raw("GET", "/api/v1/config/export")) as any) as any; },
  applyConfig(doc: any, dryRun = false): Promise<ApiResult<ApplySummary>> {
    const q = dryRun ? "?dry_run=true" : "";
    return mutate((token) => raw("POST", `/api/v1/setup/apply${q}`, doc, token));
  },
  validateConfig(doc: any): Promise<ApiResult<ApplySummary>> {
    return mutate((token) => raw("POST", "/api/v1/config/validate", doc, token));
  },
  complete(): Promise<ApiResult<{ setup_completed: boolean }>> {
    return mutate((token) => raw("POST", "/api/v1/setup/complete", undefined, token));
  },
  wizard(payload: any): Promise<ApiResult<ApplySummary>> {
    return mutate((token) => raw("POST", "/api/v1/setup/wizard", payload, token));
  },
};
