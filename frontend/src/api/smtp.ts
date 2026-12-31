// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { withCsrf } from "./csrf";
import { toResult, type ApiResult } from "./problems";

export type SmtpStatus = {
  enabled: boolean;
  configured: boolean;
  host: string;
  port: number;
  from: string;
  tls: boolean;
};

export type SmtpTestResult = {
  status: string;
  detail: string;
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

export const smtpApi = {
  async status(): Promise<ApiResult<SmtpStatus>> {
    return toResult((await raw("GET", "/api/v1/admin/smtp/status")) as any) as any;
  },
  test(toEmail: string): Promise<ApiResult<SmtpTestResult>> {
    return withCsrf(async (token) =>
      toResult((await raw("POST", "/api/v1/admin/smtp/test", { to_email: toEmail }, token)) as any) as any,
    );
  },
};
