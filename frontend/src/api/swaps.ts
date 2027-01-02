// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type SwapKind = "swap" | "giveaway";
export type SwapStatus = "open" | "accepted" | "pending_approval" | "approved" | "declined" | "withdrawn" | "expired";

export type SwapRequest = {
  id: number;
  schedule_id: number;
  requester_employee_id: number;
  requester_assignment_id: number;
  target_employee_id: number | null;
  target_assignment_id: number | null;
  kind: SwapKind;
  status: SwapStatus;
  reason: string | null;
  created_at: string;
  updated_at: string;
  accepted_at: string | null;
  decided_by: number | null;
  decided_at: string | null;
  decision_note: string | null;
  expires_at: string | null;
};

export type Candidate = {
  employee_id: number;
  employee_display_name: string;
  team_name: string | null;
  date: string;
  shift_template_name: string;
  assignment_id: number;
};

export type OpenShift = {
  assignment_id: number;
  schedule_id: number;
  date: string;
  shift_template_id: number;
  shift_template_name: string;
  week_start: string;
};

export type OpenGiveaway = {
  swap_request_id: number;
  schedule_id: number;
  assignment_id: number;
  date: string;
  shift_template_id: number;
  shift_template_name: string;
  week_start: string;
  requester_employee_id: number;
};

export type OpenShiftsOut = { open_shifts: OpenShift[]; giveaways: OpenGiveaway[] };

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
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const swapsApi = {
  async listMine(): Promise<ApiResult<SwapRequest[]>> {
    return toResult((await raw("GET", "/api/v1/me/swap-requests")) as any) as any;
  },
  create(body: { requester_assignment_id: number; kind: SwapKind; target_employee_id?: number | null; target_assignment_id?: number | null; reason?: string | null }): Promise<ApiResult<SwapRequest>> {
    return mutate((token) => raw("POST", "/api/v1/me/swap-requests", body, token));
  },
  withdraw(id: number): Promise<ApiResult<SwapRequest>> {
    return mutate((token) => raw("POST", `/api/v1/me/swap-requests/${id}/withdraw`, {}, token));
  },
  accept(id: number): Promise<ApiResult<SwapRequest>> {
    return mutate((token) => raw("POST", `/api/v1/me/swap-requests/${id}/accept`, {}, token));
  },
  async listCandidates(params: { schedule_id: number; date?: string; shift_template_id?: number }): Promise<ApiResult<Candidate[]>> {
    return toResult((await raw("GET", `/api/v1/me/swap-candidates${qs(params)}`)) as any) as any;
  },
  async listOpenShifts(schedule_id?: number): Promise<ApiResult<OpenShiftsOut>> {
    return toResult((await raw("GET", `/api/v1/me/open-shifts${qs(schedule_id ? { schedule_id } : {})}`)) as any) as any;
  },
  claimOpenShift(assignmentId: number): Promise<ApiResult<SwapRequest>> {
    return mutate((token) => raw("POST", `/api/v1/me/open-shifts/${assignmentId}/claim`, {}, token));
  },
};
