// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type NotificationItem = {
  id: number;
  kind: string;
  title: string | null;
  body: string | null;
  link: string | null;
  payload: Record<string, unknown> | null;
  read_at: string | null;
  created_at: string;
};

export type NotificationListOut = {
  items: NotificationItem[];
  next_cursor: string | null;
  unread_count: number;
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

function mutate<T>(run: (token: string) => Promise<{ data?: any; error?: unknown; response: Response }>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult((await run(token)) as any) as any);
}

function qs(params: Record<string, any>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "" && v !== false) sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const notificationsApi = {
  async list(params: { cursor?: string; unread_only?: boolean; limit?: number } = {}): Promise<ApiResult<NotificationListOut>> {
    return toResult((await raw("GET", `/api/v1/me/notifications${qs(params)}`)) as any) as any;
  },
  markRead(id: number): Promise<ApiResult<NotificationItem>> {
    return mutate((token) => raw("POST", `/api/v1/me/notifications/${id}/read`, {}, token));
  },
  markAllRead(): Promise<ApiResult<{ updated: number }>> {
    return mutate((token) => raw("POST", "/api/v1/me/notifications/read-all", {}, token));
  },
};
