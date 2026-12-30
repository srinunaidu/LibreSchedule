// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type SettingRow = {
  key: string;
  value: Record<string, any>;
  is_default: boolean;
  updated_by: number | null;
  updated_at: string | null;
};

export type SettingsList = { items: SettingRow[] };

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

export const settingsApi = {
  async list(): Promise<ApiResult<SettingsList>> {
    return toResult((await raw("GET", "/api/v1/settings")) as any) as any;
  },
  async get(key: string): Promise<ApiResult<SettingRow>> {
    return toResult((await raw("GET", `/api/v1/settings/${encodeURIComponent(key)}`)) as any) as any;
  },
  update(key: string, value: Record<string, any>): Promise<ApiResult<SettingRow>> {
    return mutate((token) =>
      raw("PUT", `/api/v1/settings/${encodeURIComponent(key)}`, { value }, token),
    );
  },
};
