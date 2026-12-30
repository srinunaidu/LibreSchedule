// SPDX-License-Identifier: Apache-2.0
import { QueryClient } from "@tanstack/react-query";

/** Singleton client; server-state (users, me) is cached and invalidated here. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});
