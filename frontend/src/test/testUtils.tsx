// SPDX-License-Identifier: Apache-2.0
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { ReactElement } from "react";

import { meQueryKey, AuthProvider } from "../auth/AuthProvider";
import type { User } from "../api";

/** Build a user fixture for tests. */
export function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 1,
    email: "admin@example.com",
    display_name: "Ada Admin",
    role_code: "admin",
    active: true,
    must_change_password: false,
    external_subject: null,
    last_login_at: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

/**
 * Render a `<Routes>` tree with QueryClient + AuthProvider + MemoryRouter.
 * Pre-seeds the `me` query (so `api.me` is never hit) unless `user` is omitted.
 */
export function renderWithRouter(
  ui: ReactElement,
  options: { initialPath?: string; user?: User | null } = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 60_000 } },
  });
  if (options.user !== undefined) {
    queryClient.setQueryData(meQueryKey, options.user);
  }
  const view = render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[options.initialPath ?? "/"]}>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { queryClient, view };
}

/** Render a plain element inside a QueryClientProvider + MemoryRouter. */
export function renderWithProviders(ui: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
  return { queryClient, view };
}
