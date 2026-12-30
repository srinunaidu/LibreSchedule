// SPDX-License-Identifier: Apache-2.0
import { notifyUnauthorized } from "../auth/session";

import type { components } from "./generated/schema";

/** RFC 7807 problem+json document returned by the API on every error. */
export type Problem = components["schemas"]["ProblemDocument"];

/**
 * Normalised result of a typed API call. Every non-2xx response is coerced
 * into a {@link Problem} so callers never branch on raw `fetch` shapes.
 */
export type ApiResult<T> =
  | { ok: true; data: T; status: number }
  | { ok: false; error: Problem; status: number; retryAfter: number | null };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Coerce an openapi-fetch error payload into a Problem document. */
export function toProblem(error: unknown, status: number): Problem {
  if (isRecord(error)) {
    return {
      type: typeof error.type === "string" ? error.type : "about:blank",
      title: typeof error.title === "string" ? error.title : "Error",
      status: typeof error.status === "number" ? error.status : status,
      code: typeof error.code === "string" ? error.code : "http_error",
      detail: typeof error.detail === "string" ? error.detail : "Request failed.",
      request_id: typeof error.request_id === "string" ? error.request_id : null,
    };
  }
  return {
    type: "about:blank",
    title: "Error",
    status,
    code: "http_error",
    detail: "Request failed.",
  };
}

/** Parse a `Retry-After` header (seconds) into a number, or `null`. */
export function parseRetryAfter(headers: Headers | undefined): number | null {
  if (!headers) {
    return null;
  }
  const value = headers.get("retry-after");
  if (!value) {
    return null;
  }
  const seconds = Number.parseInt(value, 10);
  return Number.isFinite(seconds) && seconds > 0 ? seconds : null;
}

/** Normalise an openapi-fetch response into an {@link ApiResult}. */
export function toResult<T>(raw: {
  data?: T;
  error?: unknown;
  response: Response;
}): ApiResult<T> {
  if (raw.response.ok) {
    return { ok: true, data: raw.data as T, status: raw.response.status };
  }
  const problem = toProblem(raw.error, raw.response.status);
  if (raw.response.status === 401 && problem.code === "unauthenticated") {
    // Session missing/expired/revoked. AuthProvider decides whether to act.
    notifyUnauthorized();
  }
  return {
    ok: false,
    error: problem,
    status: raw.response.status,
    retryAfter: parseRetryAfter(raw.response.headers),
  };
}

/** Structured error thrown by {@link unwrap} so react-query can surface it. */
export class ApiError extends Error {
  readonly problem: Problem;
  readonly status: number;
  readonly retryAfter: number | null;

  constructor(problem: Problem, status: number, retryAfter: number | null) {
    super(problem.detail);
    this.name = "ApiError";
    this.problem = problem;
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

/** Throw on a failed result; return the payload on success. */
export function unwrap<T>(result: ApiResult<T>): T {
  if (!result.ok) {
    throw new ApiError(result.error, result.status, result.retryAfter);
  }
  return result.data;
}

export { isRecord };
