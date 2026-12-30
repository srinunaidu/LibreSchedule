// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef } from "react";

import { strings } from "../i18n/strings";

export interface FieldError {
  /** `id` of the field this error links to. */
  field: string;
  message: string;
}

/**
 * Form-level error summary. Focuses itself on mount/submit (AC-B03-14) and
 * links each error back to its field.
 */
export function ErrorSummary({ errors }: { errors: FieldError[] }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (errors.length > 0) {
      ref.current?.focus();
    }
  }, [errors]);

  if (errors.length === 0) {
    return null;
  }

  return (
    <div className="ls-error-summary" ref={ref} tabIndex={-1} role="alert">
      <div className="ls-error-summary__title">{strings.common.errorSummaryTitle}</div>
      <ul className="ls-error-summary__list">
        {errors.map((error) => (
          <li key={error.field}>
            <a href={`#${error.field}`}>{error.message}</a>
          </li>
        ))}
      </ul>
    </div>
  );
}
