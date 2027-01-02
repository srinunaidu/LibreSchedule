// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type AlertKind =
  | "coverage_below"
  | "forecast_wmape_above"
  | "overtime_above"
  | "fairness_spread_above"
  | "open_shifts_above";

export type AlertScope = { site_id?: number; team_id?: number };

export type AlertRule = {
  id: number;
  kind: AlertKind;
  scope: AlertScope;
  threshold: number;
  enabled: boolean;
  updated_by: number | null;
  updated_at: string | null;
};

export type AlertRuleIn = {
  kind: AlertKind;
  scope: AlertScope;
  threshold: number;
  enabled?: boolean;
};

export type AlertFeedItem = {
  id: number;
  title: string | null;
  body: string | null;
  link: string | null;
  payload: Record<string, unknown> | null;
  read_at: string | null;
  created_at: string;
};

export type AlertFeed = { items: AlertFeedItem[]; unread_count: number };

export type InsightOverview = {
  date_from: string;
  date_to: string;
  generated_at: string;
  scope: { site_id: number | null; team_id: number | null };
  forecast_accuracy: {
    evaluations: number;
    mae: number | null;
    wmape: number | null;
    bias: number | null;
    wmape_trend: {
      first_wmape: number | null;
      last_wmape: number | null;
      change: number | null;
      direction: string;
    } | null;
    by_site: Array<Record<string, unknown>>;
  };
  demand_variability: {
    points: number;
    mean: number | null;
    stddev: number | null;
    cv: number | null;
    trend_slope: number | null;
    trend_direction: string;
    change_pct: number | null;
    first_value: number | null;
    last_value: number | null;
    series: Array<{ date: string; required_headcount: number }>;
    by_site: Array<Record<string, unknown>>;
  };
  fairness: {
    employees: number;
    hours_spread: number | null;
    weekend_shift_spread: number | null;
    night_shift_spread: number | null;
    overtime_hours_spread: number | null;
    average_hours: number | null;
    average_weekend_shifts: number | null;
    average_night_shifts: number | null;
    average_overtime_hours: number | null;
    solver: {
      runs: number;
      fairness_spread: Record<string, number | null>;
      stability_pct: number | null;
    };
    by_site: Array<Record<string, unknown>>;
  };
  trends: Array<Record<string, unknown>>;
};

export type FairnessSummary = {
  hours?: number;
  weekend_shifts?: number;
  night_shifts?: number;
  overtime_hours?: number;
  average_hours?: number | null;
  average_weekend_shifts?: number | null;
  average_night_shifts?: number | null;
  average_overtime_hours?: number | null;
  employees?: number;
};

export type MyFairness = {
  employee_id: number;
  date_from: string;
  date_to: string;
  own: {
    hours: number;
    weekend_shifts: number;
    night_shifts: number;
    overtime_hours: number;
  };
  team_average: FairnessSummary | null;
  site_average: FairnessSummary | null;
  peer_counts: { team: number; site: number };
};

function qs(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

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

export const insightsApi = {
  overview(params: {
    date_from?: string;
    date_to?: string;
    site_id?: number | "";
    team_id?: number | "";
  }): Promise<ApiResult<InsightOverview>> {
    return toResult((raw("GET", `/api/v1/insights/overview${qs(params)}`)) as any) as any;
  },
  myFairness(params: { date_from?: string; date_to?: string } = {}): Promise<ApiResult<MyFairness>> {
    return toResult((raw("GET", `/api/v1/me/insights/fairness${qs(params)}`)) as any) as any;
  },
  rules(): Promise<ApiResult<{ items: AlertRule[] }>> {
    return toResult((raw("GET", "/api/v1/insights/rules")) as any) as any;
  },
  createRule(body: AlertRuleIn): Promise<ApiResult<AlertRule>> {
    return mutate((token) => raw("POST", "/api/v1/insights/rules", body, token));
  },
  updateRule(id: number, body: Partial<AlertRuleIn>): Promise<ApiResult<AlertRule>> {
    return mutate((token) => raw("PATCH", `/api/v1/insights/rules/${id}`, body, token));
  },
  deleteRule(id: number): Promise<ApiResult<void>> {
    return mutate((token) => raw("DELETE", `/api/v1/insights/rules/${id}`, undefined, token));
  },
  alerts(limit = 50): Promise<ApiResult<AlertFeed>> {
    return toResult((raw("GET", `/api/v1/insights/alerts?limit=${limit}`)) as any) as any;
  },
  evaluate(body: { date_from?: string; date_to?: string; window_key?: string } = {}): Promise<ApiResult<{ id: number; kind: string; status: string }>> {
    return mutate((token) => raw("POST", "/api/v1/insights/alerts/evaluate", body, token));
  },
};
