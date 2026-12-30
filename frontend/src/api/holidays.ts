// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type HolidayRow = {
  id: number;
  site_id: number;
  date: string;
  name: string;
  created_at: string;
  updated_at: string;
};

export type HolidayPage = { items: HolidayRow[]; total: number; page: number; page_size: number };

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

export const holidaysApi = {
  async list(params: Record<string, any>): Promise<ApiResult<HolidayPage>> {
    return toResult((await raw("GET", `/api/v1/holidays${qs(params)}`)) as any) as any;
  },
  create(body: { site_id: number; date: string; name: string }): Promise<ApiResult<HolidayRow>> {
    return mutate((token) => raw("POST", "/api/v1/holidays", body, token));
  },
  update(
    id: number,
    body: { site_id?: number; date?: string; name?: string },
  ): Promise<ApiResult<HolidayRow>> {
    return mutate((token) => raw("PATCH", `/api/v1/holidays/${id}`, body, token));
  },
  remove(id: number): Promise<ApiResult<void>> {
    return mutate((token) => raw("DELETE", `/api/v1/holidays/${id}`, undefined, token));
  },
};
