// SPDX-License-Identifier: Apache-2.0

interface LoadingStateProps {
  label: string;
  rows?: number;
}

export function LoadingState({ label, rows = 4 }: LoadingStateProps) {
  return (
    <div className="ls-skeleton" role="status" aria-live="polite" aria-label={label}>
      <p className="ls-skeleton__label">{label}</p>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="ls-skeleton__row" />
      ))}
    </div>
  );
}
