// SPDX-License-Identifier: Apache-2.0
import { apiClient } from "./client";
import { toProblem, toResult, type ApiResult } from "./problems";

/** CSRF token for the current session, cached for reuse (AD-6 double-submit). */
let cachedToken: string | null = null;

/**
 * Fetch and cache the CSRF token from `GET /api/v1/auth/csrf`. When `force` is
 * set, ignore the cache (used on the single retry after a `csrf_failure`).
 */
export async function getCsrfToken(force = false): Promise<ApiResult<string>> {
  if (cachedToken !== null && !force) {
    return { ok: true, data: cachedToken, status: 200 };
  }
  const raw = await apiClient.GET("/api/v1/auth/csrf");
  const result = toResult(raw);
  if (result.ok) {
    cachedToken = result.data.csrf_token;
    return { ok: true, data: cachedToken, status: result.status };
  }
  cachedToken = null;
  return { ok: false, error: result.error, status: result.status, retryAfter: result.retryAfter };
}

/** Drop the cached token (login/logout rotate the session, invalidating it). */
export function resetCsrfToken(): void {
  cachedToken = null;
}

/**
 * Run a state-changing request with a valid CSRF token, retrying exactly once
 * after a `403 csrf_failure` (AC-B03-4). Returns the underlying failure when the
 * token fetch itself fails (e.g. 401 → session expired).
 */
export async function withCsrf<T>(
  run: (csrfToken: string) => Promise<ApiResult<T>>,
): Promise<ApiResult<T>> {
  const fetched = await getCsrfToken();
  if (!fetched.ok) {
    return fetched;
  }
  const first = await run(fetched.data);
  if (first.ok || first.status !== 403 || first.error.code !== "csrf_failure") {
    return first;
  }
  const refetched = await getCsrfToken(true);
  if (!refetched.ok) {
    return refetched;
  }
  return run(refetched.data);
}

/** Re-exported for tests that assert the csrf_failure code is detected. */
export { toProblem };
