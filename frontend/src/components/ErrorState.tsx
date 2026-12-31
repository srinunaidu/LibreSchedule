// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

interface ErrorStateProps {
  message: string;
  action?: ReactNode;
}

export function ErrorState({ message, action }: ErrorStateProps) {
  return (
    <div className="ls-empty ls-empty--error" role="alert">
      <p className="ls-empty__message">{message}</p>
      {action ? <div className="ls-empty__action">{action}</div> : null}
    </div>
  );
}
