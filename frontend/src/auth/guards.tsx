// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { ROLE_HOME, asRoleCode, type RoleCode } from "../api";
import { BrandLogo } from "../components/Brand";
import { strings } from "../i18n/strings";
import { useAuth } from "./AuthProvider";

/** Build a `/signin` URL that restores `next` after sign-in. */
export function buildSignInUrl(next?: string | null): string {
  if (!next || next === "/") {
    return "/signin";
  }
  // Only allow same-origin absolute paths (never `//host` or full URLs).
  if (!next.startsWith("/") || next.startsWith("//")) {
    return "/signin";
  }
  return `/signin?${new URLSearchParams({ next }).toString()}`;
}

/** Home path for a role (Admin/Analyst → Dashboard, ESS → My schedule). */
export function roleHome(role: RoleCode): string {
  return ROLE_HOME[role] ?? "/dashboard";
}

export function PageLoader() {
  return (
    <div className="ls-shell-loader" role="status" aria-live="polite">
      <div className="ls-loader-card">
        <BrandLogo tone="light" className="ls-loader-logo" />
        <span className="ls-loader-spinner" aria-hidden="true" />
        <span className="ls-loader-text">{strings.app.tagline}</span>
        <span className="ls-visually-hidden">{strings.common.loading}</span>
      </div>
    </div>
  );
}

/**
 * Gate that requires a signed-in user. Redirects unauthenticated visitors to
 * `/signin?next=…` and `must_change_password` users to the forced-change gate.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <PageLoader />;
  }

  if (status !== "authenticated" || !user) {
    const next = location.pathname + location.search;
    return <Navigate to={buildSignInUrl(next)} replace />;
  }

  if (user.must_change_password && location.pathname !== "/change-password") {
    return <Navigate to="/change-password" replace />;
  }

  return <>{children}</>;
}

/** Gate that additionally requires a specific role (Admin-only pages). */
export function RequireRole({
  role,
  children,
}: {
  role: RoleCode | readonly RoleCode[];
  children: ReactNode;
}) {
  const { user } = useAuth();
  const roles = Array.isArray(role) ? role : [role];

  if (!user) {
    return <Navigate to="/signin" replace />;
  }
  if (!roles.includes(asRoleCode(user.role_code))) {
    return <Navigate to={roleHome(asRoleCode(user.role_code))} replace />;
  }
  return <>{children}</>;
}
