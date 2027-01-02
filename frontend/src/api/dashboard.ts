// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { toResult, type ApiResult } from "./problems";

export type ChecklistItem = {
  key: string;
  done: boolean;
  count: number;
  link: string;
};

export type DashboardData = {
  role: string;
  generated_at: string;
  redirect?: string | null;
  checklist?: ChecklistItem[];
  system?: Record<string, any>;
  update?: Record<string, any>;
  counts?: Record<string, any>;
  drafts?: Array<Record<string, any>>;
  approvals?: Record<string, any>;
  shortages?: Record<string, any>;
  alerts?: Record<string, any>;
};

async function rawGet(path: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const response = await fetch(path, { method: "GET", credentials: "same-origin" });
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

export const dashboardApi = {
  async get(): Promise<ApiResult<DashboardData>> {
    return toResult((await rawGet("/api/v1/dashboard")) as any) as any;
  },
};
