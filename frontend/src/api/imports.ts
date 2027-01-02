// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { apiClient } from "./client";
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";
import type { components } from "./generated/schema";

export type ImportBatch = components["schemas"]["ImportBatchOut"];
export type ImportBatchList = components["schemas"]["ImportBatchListOut"];
export type ImportRow = components["schemas"]["ImportRowOut"];
export type ImportRowList = components["schemas"]["ImportRowListOut"];
export type UploadResponse = components["schemas"]["ImportUploadResponse"];

type Raw<T> = { data?: T; error?: unknown; response: Response };
const csrfHeader = (token: string): { "X-CSRF-Token": string } => ({ "X-CSRF-Token": token });

function mutate<T>(run: (token: string) => Promise<Raw<T>>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult(await run(token)) as any);
}

export const importsApi = {
  async list(params?: { type?: string; status?: string; page?: number }): Promise<ApiResult<ImportBatchList>> {
    return toResult(
      await apiClient.GET("/api/v1/imports", {
        params: { query: { type: params?.type, status: params?.status, page: params?.page } as any },
      }) as any,
    ) as any;
  },
  async get(id: number): Promise<ApiResult<ImportBatch>> {
    return toResult(
      await apiClient.GET("/api/v1/imports/{batch_id}", { params: { path: { batch_id: id } } }) as any,
    ) as any;
  },
  upload(file: File): Promise<ApiResult<UploadResponse>> {
    return mutate((token) => {
      const form = new FormData();
      form.append("file", file);
      return apiClient.POST("/api/v1/imports/uploads", {
        // multipart upload; bodySerializer preserves FormData boundary
        body: form as any,
        bodySerializer: (b: any) => b,
        headers: csrfHeader(token),
      } as any) as any;
    });
  },
  setType(id: number, body: { type: string; confirm_duplicate?: boolean }): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/type", {
        params: { path: { batch_id: id } },
        body: body as any,
        headers: csrfHeader(token),
      } as any) as any,
    );
  },
  setMapping(id: number, mapping: Record<string, string>): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/mapping", {
        params: { path: { batch_id: id } },
        body: { mapping } as any,
        headers: csrfHeader(token),
      } as any) as any,
    );
  },
  validate(id: number): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/validate", {
        params: { path: { batch_id: id } },
        headers: csrfHeader(token),
      } as any) as any,
    );
  },
  dryRun(id: number): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/dry-run", {
        params: { path: { batch_id: id } },
        headers: csrfHeader(token),
      } as any) as any,
    );
  },
  commit(
    id: number,
    body: { confirm: boolean; allow_partial: boolean; deactivate_missing?: boolean; idempotency_key: string },
  ): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/commit", {
        params: { path: { batch_id: id }, header: { "Idempotency-Key": body.idempotency_key } as any },
        body: body as any,
        headers: { ...csrfHeader(token), "Idempotency-Key": body.idempotency_key } as any,
      } as any) as any,
    );
  },
  invitesCsvUrl(id: number): string {
    return `/api/v1/imports/${id}/invites.csv`;
  },
  cancel(id: number): Promise<ApiResult<ImportBatch>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/imports/{batch_id}/cancel", {
        params: { path: { batch_id: id } },
        headers: csrfHeader(token),
      } as any) as any,
    );
  },
  async rows(id: number, status?: string): Promise<ApiResult<ImportRowList>> {
    return toResult(
      await apiClient.GET("/api/v1/imports/{batch_id}/rows", {
        params: { path: { batch_id: id }, query: { status } as any },
      }) as any,
    ) as any;
  },
  errorsCsvUrl(id: number): string {
    return `/api/v1/imports/${id}/errors.csv`;
  },
  originalUrl(id: number): string {
    return `/api/v1/imports/${id}/file`;
  },
  templateUrl(type: string, format: "csv" | "xlsx"): string {
    return `/api/v1/imports/templates/${encodeURIComponent(type)}?format=${format}`;
  },
};

export const IMPORT_TYPES = [
  "sites",
  "teams",
  "job_roles",
  "skills",
  "shift_blocks",
  "shift_templates",
  "shift_patterns",
  "pattern_slots",
  "holidays",
  "employees",
  "employee_skills",
  "pattern_assignments",
  "availability",
  "time_off",
  "demand_history",
  "demand_template",
  "attendance",
  "users",
] as const;
