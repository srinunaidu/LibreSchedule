// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

interface EmptyStateProps {
  message: string;
  action?: ReactNode;
}

export function EmptyState({ message, action }: EmptyStateProps) {
  return (
    <div className="ls-empty" role="status">
      <p className="ls-empty__message">{message}</p>
      {action ? <div className="ls-empty__action">{action}</div> : null}
    </div>
  );
}
