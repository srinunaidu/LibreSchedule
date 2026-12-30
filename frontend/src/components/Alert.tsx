// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

export type AlertKind = "info" | "error" | "success" | "warning";

/** Page-level banner. `role="alert"` for errors so screen readers announce it. */
export function Alert({
  kind = "info",
  children,
}: {
  kind?: AlertKind;
  children: ReactNode;
}) {
  return (
    <div className={`ls-alert ls-alert--${kind}`} role={kind === "error" ? "alert" : "status"}>
      <div>{children}</div>
    </div>
  );
}
