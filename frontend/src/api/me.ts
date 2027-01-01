// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type MeProfile = {
  id: number;
  email: string;
  display_name: string | null;
  role_code: string;
  active: boolean;
  must_change_password: boolean;
  external_subject: string | null;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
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

export const meApi = {
  async getProfile(): Promise<ApiResult<MeProfile>> {
    return toResult((await raw("GET", "/api/v1/me/profile")) as any) as any;
  },
  updateProfile(body: { display_name?: string | null }): Promise<ApiResult<MeProfile>> {
    return withCsrf(async (token) => toResult((await raw("PATCH", "/api/v1/me/profile", body, token)) as any) as any);
  },
};
