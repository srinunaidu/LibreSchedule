// SPDX-License-Identifier: Apache-2.0
import { apiClient } from "./client";
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";
import type { components } from "./generated/schema";

export type ForecastRun = components["schemas"]["ForecastRunOut"];
export type ForecastRunPage = components["schemas"]["ForecastRunPage"];
export type ForecastRunCreateOut = components["schemas"]["ForecastRunCreateOut"];
export type ForecastRow = components["schemas"]["ForecastOut"];
export type ForecastPage = components["schemas"]["ForecastPage"];
export type ForecastEvaluation = components["schemas"]["EvaluationOut"];
export type EvaluationPage = components["schemas"]["EvaluationPage"];
export type ForecastOverride = components["schemas"]["OverrideOut"];
export type OverridePage = components["schemas"]["OverridePage"];
export type ForecastModel = components["schemas"]["ForecastModelOut"];
export type ForecastModelList = components["schemas"]["ForecastModelListOut"];

type Raw<T> = { data?: T; error?: unknown; response: Response };
const csrfHeader = (token: string): { "X-CSRF-Token": string } => ({ "X-CSRF-Token": token });

function mutate<T>(run: (token: string) => Promise<Raw<T>>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult((await run(token)) as unknown as Raw<T>));
}

export const forecastsApi = {
  async listRuns(params?: { page?: number; page_size?: number; site_id?: number; status?: string }): Promise<ApiResult<ForecastRunPage>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecasts/runs", { params: { query: params ?? {} } })) as unknown as Raw<ForecastRunPage>,
    );
  },
  async getRun(runId: number): Promise<ApiResult<ForecastRun>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecasts/runs/{run_id}", { params: { path: { run_id: runId } } })) as unknown as Raw<ForecastRun>,
    );
  },
  createRun(
    body: {
      site_id?: number | null;
      horizon_start?: string | null;
      horizon_weeks?: number | null;
      method?: "dow_trend" | "dow_median" | null;
      model_id?: string | null;
    },
    idempotencyKey: string,
  ): Promise<ApiResult<ForecastRunCreateOut>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/forecasts/runs", {
        body,
        headers: { ...csrfHeader(token), "Idempotency-Key": idempotencyKey },
      }) as unknown as Promise<Raw<ForecastRunCreateOut>>,
    );
  },
  async listModels(): Promise<ApiResult<ForecastModelList>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecasts/models")) as unknown as Raw<ForecastModelList>,
    );
  },
  cancelRun(runId: number): Promise<ApiResult<ForecastRun>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/forecasts/runs/{run_id}/cancel", {
        params: { path: { run_id: runId } },
        headers: csrfHeader(token),
      }) as unknown as Promise<Raw<ForecastRun>>,
    );
  },
  async listForecasts(params: {
    page?: number; page_size?: number; run_id?: number; site_id?: number; team_id?: number;
    job_role_id?: number; shift_block_id?: number; date_from?: string; date_to?: string;
  }): Promise<ApiResult<ForecastPage>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecasts", { params: { query: params } })) as unknown as Raw<ForecastPage>,
    );
  },
  async listEvaluations(params: {
    page?: number; page_size?: number; run_id?: number; site_id?: number; team_id?: number;
    job_role_id?: number; shift_block_id?: number; date_from?: string; date_to?: string;
  }): Promise<ApiResult<EvaluationPage>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecasts/evaluations", { params: { query: params } })) as unknown as Raw<EvaluationPage>,
    );
  },
  async listOverrides(params: {
    page?: number; page_size?: number; team_id?: number; job_role_id?: number; shift_block_id?: number;
    date_from?: string; date_to?: string;
  }): Promise<ApiResult<OverridePage>> {
    return toResult(
      (await apiClient.GET("/api/v1/forecast-overrides", { params: { query: params } })) as unknown as Raw<OverridePage>,
    );
  },
  upsertOverride(body: {
    team_id: number; job_role_id: number; shift_block_id: number; date: string; required_headcount: number; reason?: string | null;
  }): Promise<ApiResult<ForecastOverride>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/forecast-overrides", { body, headers: csrfHeader(token) }) as unknown as Promise<Raw<ForecastOverride>>,
    );
  },
  patchOverride(id: number, body: { required_headcount?: number | null; reason?: string | null }): Promise<ApiResult<ForecastOverride>> {
    return mutate((token) =>
      apiClient.PATCH("/api/v1/forecast-overrides/{override_id}", {
        params: { path: { override_id: id } },
        body,
        headers: csrfHeader(token),
      }) as unknown as Promise<Raw<ForecastOverride>>,
    );
  },
  deleteOverride(id: number): Promise<ApiResult<{ ok: boolean }>> {
    return mutate((token) =>
      apiClient.DELETE("/api/v1/forecast-overrides/{override_id}", {
        params: { path: { override_id: id } },
        headers: csrfHeader(token),
      }) as unknown as Promise<Raw<{ ok: boolean }>>,
    );
  },
};
