// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "success" | "warning" | "danger" | "info";

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span className={["ls-badge", `ls-badge--${tone}`, className ?? ""].filter(Boolean).join(" ")}>
      {children}
    </span>
  );
}
