// SPDX-License-Identifier: Apache-2.0
import { Component, type ErrorInfo, type ReactNode } from "react";

import { ServerErrorPage } from "../pages/ErrorPages";

interface State {
  hasError: boolean;
  referenceId: string | null;
}

function newReferenceId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `client-${Date.now().toString(36)}`;
  }
}

/** Top-level render-error boundary → 500 page with a reference id only. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { hasError: false, referenceId: null };

  static getDerivedStateFromError(): State {
    return { hasError: true, referenceId: newReferenceId() };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Logged for the developer; never rendered to the user (AC-B03-11).
    console.error("Uncaught render error", error, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return <ServerErrorPage referenceId={this.state.referenceId} />;
    }
    return this.props.children;
  }
}
