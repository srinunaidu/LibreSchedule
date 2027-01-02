// SPDX-License-Identifier: Apache-2.0
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Problem, type User } from "../api";
import { resetCsrfToken } from "../api/csrf";
import { setUnauthorizedHandler } from "./session";

export const meQueryKey = ["auth", "me"] as const;

export type AuthStatus = "loading" | "authenticated" | "unauthenticated" | "error";

export type SignInResult =
  | { ok: true; user: User }
  | { ok: false; problem: Problem; retryAfter: number | null };

interface AuthContextValue {
  user: User | null;
  status: AuthStatus;
  sessionExpired: boolean;
  clearSessionExpired: () => void;
  signIn: (email: string, password: string) => Promise<SignInResult>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [sessionExpired, setSessionExpired] = useState(false);

  const me = useQuery({
    queryKey: meQueryKey,
    queryFn: async (): Promise<User | null> => {
      const res = await api.me();
      if (!res.ok) {
        // 401/403 on /auth/me means "not signed in" — never a hard error.
        if (res.status === 401 || res.status === 403) {
          return null;
        }
        throw new Error(`me failed: ${res.status} ${res.error.code}`);
      }
      return res.data;
    },
    retry: false,
    staleTime: 60_000,
  });

  const user = me.data ?? null;
  const status: AuthStatus = me.isPending
    ? "loading"
    : me.isError
      ? "error"
      : user
        ? "authenticated"
        : "unauthenticated";

  // Keep the latest user available to the global 401 handler without a re-register.
  const userRef = useRef<User | null>(null);
  userRef.current = user;

  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (userRef.current) {
        queryClient.setQueryData(meQueryKey, null);
        setSessionExpired(true);
      }
    });
    return () => setUnauthorizedHandler(null);
  }, [queryClient]);

  const signIn = useCallback(
    async (email: string, password: string): Promise<SignInResult> => {
      const res = await api.login(email, password);
      if (!res.ok) {
        return { ok: false, problem: res.error, retryAfter: res.retryAfter };
      }
      resetCsrfToken(); // new session → previous CSRF token is invalid
      queryClient.setQueryData(meQueryKey, res.data.user);
      return { ok: true, user: res.data.user };
    },
    [queryClient],
  );

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Best-effort: the local session is cleared regardless.
    }
    resetCsrfToken();
    queryClient.removeQueries();
    queryClient.setQueryData(meQueryKey, null);
    setSessionExpired(false);
  }, [queryClient]);

  const clearSessionExpired = useCallback(() => setSessionExpired(false), []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, sessionExpired, clearSessionExpired, signIn, signOut }),
    [user, status, sessionExpired, clearSessionExpired, signIn, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}

/** Optional variant for decorative/admin-only controls that may render in tests without a provider. */
export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}
