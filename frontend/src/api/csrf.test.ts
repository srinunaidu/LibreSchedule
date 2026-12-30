// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  GET: vi.fn(),
  POST: vi.fn(),
  PATCH: vi.fn(),
}));

vi.mock("./client", () => ({
  apiClient: { GET: mocks.GET, POST: mocks.POST, PATCH: mocks.PATCH },
}));

import { getCsrfToken, resetCsrfToken, withCsrf } from "./csrf";
import { api } from "./index";
import type { ApiResult, Problem } from "./problems";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function csrfFetch(token: string) {
  return { data: { csrf_token: token }, response: jsonResponse({ csrf_token: token }) };
}

function problem(code: string, status: number): Problem {
  return { type: "about:blank", title: "Error", status, code, detail: "d" };
}

beforeEach(() => {
  vi.clearAllMocks();
  resetCsrfToken();
});

describe("withCsrf (AC-B03-4)", () => {
  it("re-fetches the token and retries exactly once on csrf_failure", async () => {
    mocks.GET.mockResolvedValueOnce(csrfFetch("tok1")).mockResolvedValueOnce(csrfFetch("tok2"));
    const run = vi
      .fn<(token: string) => Promise<ApiResult<string>>>()
      .mockResolvedValueOnce({
        ok: false,
        error: problem("csrf_failure", 403),
        status: 403,
        retryAfter: null,
      })
      .mockResolvedValueOnce({ ok: true, data: "done", status: 200 });

    const result = await withCsrf(run);

    expect(result).toEqual({ ok: true, data: "done", status: 200 });
    expect(run).toHaveBeenCalledTimes(2);
    expect(run).toHaveBeenNthCalledWith(1, "tok1");
    expect(run).toHaveBeenNthCalledWith(2, "tok2");
    expect(mocks.GET).toHaveBeenCalledTimes(2);
  });

  it("does not retry on a non-csrf 403", async () => {
    mocks.GET.mockResolvedValue(csrfFetch("tok1"));
    const run = vi
      .fn<(token: string) => Promise<ApiResult<string>>>()
      .mockResolvedValue({ ok: false, error: problem("forbidden", 403), status: 403, retryAfter: null });

    await withCsrf(run);

    expect(run).toHaveBeenCalledTimes(1);
    expect(mocks.GET).toHaveBeenCalledTimes(1);
  });

  it("propagates a failed token fetch (401) without running the mutation", async () => {
    mocks.GET.mockResolvedValue({ data: undefined, response: jsonResponse(problem("unauthenticated", 401), 401) });
    const run = vi.fn();

    const result = await withCsrf(run);

    expect(result.ok).toBe(false);
    expect(run).not.toHaveBeenCalled();
  });
});

describe("CSRF header on state-changing requests (AC-B03-4)", () => {
  it("attaches X-CSRF-Token from /auth/csrf to PATCH /users/{id}", async () => {
    mocks.GET.mockResolvedValue(csrfFetch("tok"));
    mocks.PATCH.mockResolvedValue({ data: { id: 1 }, response: jsonResponse({ id: 1 }) });

    await api.updateUser(1, { role_code: "analyst" });

    expect(mocks.GET).toHaveBeenCalledWith("/api/v1/auth/csrf");
    expect(mocks.PATCH).toHaveBeenCalledWith(
      "/api/v1/users/{user_id}",
      expect.objectContaining({
        headers: { "X-CSRF-Token": "tok" },
        params: { path: { user_id: 1 } },
        body: { role_code: "analyst" },
      }),
    );
  });

  it("reuses a cached token across mutations", async () => {
    mocks.GET.mockResolvedValue(csrfFetch("tok"));
    mocks.POST.mockResolvedValue({ data: { status: "ok" }, response: jsonResponse({ status: "ok" }) });

    await api.logout();
    await api.logout();

    expect(mocks.GET).toHaveBeenCalledTimes(1);
    expect(mocks.POST).toHaveBeenCalledTimes(2);
  });
});

describe("getCsrfToken", () => {
  it("returns the cached token without refetching", async () => {
    mocks.GET.mockResolvedValue(csrfFetch("tok"));
    await getCsrfToken();
    const again = await getCsrfToken();
    expect(again).toEqual({ ok: true, data: "tok", status: 200 });
    expect(mocks.GET).toHaveBeenCalledTimes(1);
  });
});
