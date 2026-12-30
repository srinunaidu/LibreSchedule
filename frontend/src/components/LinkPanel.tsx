// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";

import { strings } from "../i18n/strings";

/** One-time invite/reset link shown once, with a copy button and expiry. */
export function LinkPanel({
  value,
  intro,
  expiry,
}: {
  value: string;
  intro: string;
  expiry?: string;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      // Clipboard unavailable (e.g. non-secure context); leave selection to the user.
    }
  }

  return (
    <div className="ls-link-panel">
      <p>{intro}</p>
      <p className="ls-link-panel__value" data-testid="issued-link">
        {value}
      </p>
      {expiry ? <p className="ls-meta">{expiry}</p> : null}
      <button
        className="ls-button ls-button--secondary ls-button--sm"
        type="button"
        onClick={copy}
      >
        {copied ? strings.common.copied : strings.common.copy}
      </button>
    </div>
  );
}
