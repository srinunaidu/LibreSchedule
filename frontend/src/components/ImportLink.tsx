// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { asRoleCode } from "../api";
import { useOptionalAuth } from "../auth/AuthProvider";
import { strings } from "../i18n/strings";

/** Admin-only shortcut into the Import center with a preselected import type. */
export function ImportLink({ type }: { type: string }) {
  const auth = useOptionalAuth();
  const user = auth?.user ?? null;
  if (!user || asRoleCode(user.role_code) !== "admin") return null;
  return (
    <Link
      className="ls-button ls-button--secondary ls-button--sm"
      to={`/imports?type=${encodeURIComponent(type)}`}
    >
      {strings.common.importData}
    </Link>
  );
}
