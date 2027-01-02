// SPDX-License-Identifier: Apache-2.0
import { apiClient } from "./client";
import { withCsrf } from "./csrf";
import { toResult, type ApiResult, type Problem } from "./problems";

import type { components } from "./generated/schema";

export type User = components["schemas"]["UserOut"];
/** The three roles seeded by B02 (roles.code). */
export type RoleCode = "admin" | "manager" | "analyst" | "ess";
export type UserPage = components["schemas"]["UserPage"];
export type IssuedToken = components["schemas"]["IssuedTokenResponse"];
export type SignupRequestReceived = components["schemas"]["SignupRequestReceived"];
export type SignupRequestOut = components["schemas"]["SignupRequestOut"];
export type SignupRequestPage = components["schemas"]["SignupRequestPage"];

export type { Problem, ApiResult };

export const ROLE_HOME: Record<RoleCode, string> = {
  admin: "/dashboard",
  manager: "/dashboard",
  analyst: "/dashboard",
  ess: "/my-schedule",
};

/** All known roles, in display order. */
export const ROLES: readonly RoleCode[] = ["admin", "manager", "analyst", "ess"] as const;

/** Coerce a backend `role_code` string into the known role union. */
export function asRoleCode(code: string): RoleCode {
  return ROLES.includes(code as RoleCode) ? (code as RoleCode) : "ess";
}

type Raw<T> = { data?: T; error?: unknown; response: Response };

const csrfHeader = (token: string): { "X-CSRF-Token": string } => ({
  "X-CSRF-Token": token,
});

/** A mutation decorated with CSRF double-submit + single retry. */
function mutate<T>(run: (token: string) => Promise<Raw<T>>): Promise<ApiResult<T>> {
  return withCsrf(async (token) => toResult(await run(token)));
}

export const api = {
  // --- Auth (no CSRF on login / token acceptance) ---
  async login(
    email: string,
    password: string,
  ): Promise<ApiResult<components["schemas"]["LoginResponse"]>> {
    return toResult(await apiClient.POST("/api/v1/auth/login", { body: { email, password } }));
  },
  async me(): Promise<ApiResult<User>> {
    return toResult(await apiClient.GET("/api/v1/auth/me"));
  },
  async acceptInvite(
    token: string,
    password: string,
  ): Promise<ApiResult<components["schemas"]["LoginResponse"]>> {
    return toResult(
      await apiClient.POST("/api/v1/auth/accept-invite", { body: { token, password } }),
    );
  },
  async acceptReset(
    token: string,
    password: string,
  ): Promise<ApiResult<components["schemas"]["LoginResponse"]>> {
    return toResult(
      await apiClient.POST("/api/v1/auth/accept-reset", { body: { token, password } }),
    );
  },

  // --- Auth (CSRF-protected) ---
  logout(): Promise<ApiResult<components["schemas"]["LogoutResponse"]>> {
    return mutate((token) => apiClient.POST("/api/v1/auth/logout", { headers: csrfHeader(token) }));
  },
  changePassword(
    currentPassword: string,
    newPassword: string,
  ): Promise<ApiResult<User>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/auth/change-password", {
        body: { current_password: currentPassword, new_password: newPassword },
        headers: csrfHeader(token),
      }),
    );
  },

  // --- Users ---
  async listUsers(params: { page?: number; page_size?: number }): Promise<ApiResult<UserPage>> {
    return toResult(await apiClient.GET("/api/v1/users", { params: { query: params } }));
  },
  async getUser(userId: number): Promise<ApiResult<User>> {
    return toResult(
      await apiClient.GET("/api/v1/users/{user_id}", { params: { path: { user_id: userId } } }),
    );
  },
  createUser(body: {
    email: string;
    role_code: string;
    display_name?: string | null;
    employee_id?: number | null;
  }): Promise<ApiResult<User>> {
    return mutate((token) => apiClient.POST("/api/v1/users", { body, headers: csrfHeader(token) }));
  },
  updateUser(
    userId: number,
    body: components["schemas"]["UpdateUserRequest"],
  ): Promise<ApiResult<User>> {
    return mutate((token) =>
      apiClient.PATCH("/api/v1/users/{user_id}", {
        params: { path: { user_id: userId } },
        body,
        headers: csrfHeader(token),
      }),
    );
  },
  inviteUser(userId: number): Promise<ApiResult<IssuedToken>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/users/{user_id}/invite", {
        params: { path: { user_id: userId } },
        headers: csrfHeader(token),
      }),
    );
  },
  resetPassword(userId: number): Promise<ApiResult<IssuedToken>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/users/{user_id}/reset-password", {
        params: { path: { user_id: userId } },
        headers: csrfHeader(token),
      }),
    );
  },

  // --- Signup (B03a) ---
  signup(body: {
    email: string;
    display_name: string;
    password: string;
  }): Promise<ApiResult<SignupRequestReceived>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/auth/signup", { body, headers: csrfHeader(token) }),
    );
  },
  async signupStatus(requestId: number): Promise<ApiResult<components["schemas"]["SignupStatusOut"]>> {
    return toResult(
      await apiClient.GET("/api/v1/auth/signup/{request_id}", {
        params: { path: { request_id: requestId } },
      }),
    );
  },
  async listSignupRequests(params: {
    status?: string | null;
    page?: number;
    page_size?: number;
  }): Promise<ApiResult<SignupRequestPage>> {
    return toResult(
      await apiClient.GET("/api/v1/admin/signup-requests", { params: { query: params } }),
    );
  },
  approveSignupRequest(
    requestId: number,
    body: { role_code: string; review_reason?: string | null },
  ): Promise<ApiResult<SignupRequestOut>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/admin/signup-requests/{request_id}/approve", {
        params: { path: { request_id: requestId } },
        body,
        headers: csrfHeader(token),
      }),
    );
  },
  rejectSignupRequest(
    requestId: number,
    body: { review_reason: string },
  ): Promise<ApiResult<SignupRequestOut>> {
    return mutate((token) =>
      apiClient.POST("/api/v1/admin/signup-requests/{request_id}/reject", {
        params: { path: { request_id: requestId } },
        body,
        headers: csrfHeader(token),
      }),
    );
  },
};

export type Api = typeof api;
