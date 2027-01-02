// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";
import type { Schedule, ScheduleAssignment } from "./schedules";

export type EditorDay = { date: string; weekday: number; locked: boolean };

export type EditorTimeOff = {
  id: number;
  employee_id: number;
  start_date: string;
  end_date: string;
  partial_day: string;
};

export type EditorAvailabilityRule = {
  id: number;
  employee_id: number;
  weekday: number;
  kind: string;
  start_time: string | null;
  end_time: string | null;
};

export type EditorAvailabilityOverride = {
  id: number;
  employee_id: number;
  date: string;
  kind: string;
  start_time: string | null;
  end_time: string | null;
};

export type ScheduleEditorState = {
  schedule: Schedule;
  assignments: ScheduleAssignment[];
  today: string;
  editable: boolean;
  read_only_reason: string | null;
  days: EditorDay[];
  time_off: EditorTimeOff[];
  availability_rules: EditorAvailabilityRule[];
  availability_overrides: EditorAvailabilityOverride[];
};

export type EditorAssignmentInput = {
  employee_id: number | null;
  shift_template_id: number;
  date: string;
  locked?: boolean;
  source?: string;
  reason?: string | null;
};

export type EditorAssignmentPatch = {
  employee_id?: number | null;
  shift_template_id?: number;
  date?: string;
  locked?: boolean;
  reason?: string | null;
};

export type EditorBulkInput = {
  action: "copy_day" | "clear_day" | "copy_previous_week";
  source_date?: string;
  target_date?: string;
  replace?: boolean;
  reason?: string | null;
};

export type EditorBulkOut = {
  action: string;
  target_date: string | null;
  created: number;
  deleted: number;
  skipped?: number;
  items: ScheduleAssignment[];
};

export type EditorCellInput = {
  employee_id: number | null;
  date: string;
  shift_template_id?: number | null;
};

export type EditorCellsBulkInput = {
  action: "assign" | "unassign";
  cells: EditorCellInput[];
  locked?: boolean | null;
  reason?: string | null;
};

export type EditorCellsBulkOut = {
  action: string;
  created: number;
  updated: number;
  deleted: number;
  items: ScheduleAssignment[];
};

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
  method: string,
  path: string,
  body?: unknown,
): Promise<ApiResult<T>> {
  return withCsrf(async (token) =>
    toResult((await raw(method, path, body, token)) as any) as any,
  );
}

export const scheduleEditorApi = {
  async get(scheduleId: number): Promise<ApiResult<ScheduleEditorState>> {
    return toResult(
      (await raw("GET", `/api/v1/schedule-editor/${scheduleId}`)) as any,
    ) as any;
  },
  createAssignment(
    scheduleId: number,
    body: EditorAssignmentInput,
  ): Promise<ApiResult<ScheduleAssignment>> {
    return mutate("POST", `/api/v1/schedule-editor/${scheduleId}/assignments`, body);
  },
  updateAssignment(
    scheduleId: number,
    assignmentId: number,
    body: EditorAssignmentPatch,
  ): Promise<ApiResult<ScheduleAssignment>> {
    return mutate(
      "PATCH",
      `/api/v1/schedule-editor/${scheduleId}/assignments/${assignmentId}`,
      body,
    );
  },
  deleteAssignment(
    scheduleId: number,
    assignmentId: number,
    reason?: string,
  ): Promise<ApiResult<{ deleted: boolean; id: number }>> {
    const q = reason ? `?reason=${encodeURIComponent(reason)}` : "";
    return mutate(
      "DELETE",
      `/api/v1/schedule-editor/${scheduleId}/assignments/${assignmentId}${q}`,
      undefined,
    );
  },
  bulk(scheduleId: number, body: EditorBulkInput): Promise<ApiResult<EditorBulkOut>> {
    return mutate("POST", `/api/v1/schedule-editor/${scheduleId}/bulk`, body);
  },
  bulkCells(scheduleId: number, body: EditorCellsBulkInput): Promise<ApiResult<EditorCellsBulkOut>> {
    return mutate("POST", `/api/v1/schedule-editor/${scheduleId}/bulk-cells`, body);
  },
};
