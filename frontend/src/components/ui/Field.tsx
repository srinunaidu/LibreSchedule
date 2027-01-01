// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

/** Labelled form field wrapper with hint and error slots. */
export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  className,
}: {
  label: string;
  htmlFor?: string;
  hint?: string;
  error?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={["ls-field", className ?? ""].filter(Boolean).join(" ")}>
      <label className="ls-label" htmlFor={htmlFor}>
        {label}
      </label>
      {children}
      {hint ? <p className="ls-field-hint">{hint}</p> : null}
      {error ? (
        <p className="ls-field-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
