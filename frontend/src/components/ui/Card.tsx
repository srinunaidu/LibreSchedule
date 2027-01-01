// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

export interface CardProps {
  title?: string;
  description?: string;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
}

/** Elevated content surface for grouping page sections. */
export function Card({ title, description, actions, children, className }: CardProps) {
  return (
    <section className={["ls-panel", className ?? ""].filter(Boolean).join(" ")}>
      {title || actions || description ? (
        <header className="ls-panel__header">
          <div>
            {title ? <h3 className="ls-panel__title">{title}</h3> : null}
            {description ? <p className="ls-panel__desc">{description}</p> : null}
          </div>
          {actions ? <div className="ls-panel__actions">{actions}</div> : null}
        </header>
      ) : null}
      {children}
    </section>
  );
}

export interface StatCardProps {
  label: string;
  value: string | number;
  hint?: string;
  icon?: ReactNode;
  tone?: "primary" | "success" | "warning" | "danger" | "neutral";
}

/** Compact KPI card for dashboards and overview screens. */
export function StatCard({ label, value, hint, icon, tone = "primary" }: StatCardProps) {
  return (
    <article className={`ls-stat-card ls-stat-card--${tone}`}>
      <div className="ls-stat-card__top">
        <span className="ls-stat-card__label">{label}</span>
        {icon ? (
          <span className="ls-stat-card__icon" aria-hidden="true">
            {icon}
          </span>
        ) : null}
      </div>
      <div className="ls-stat-card__value">{value}</div>
      {hint ? <div className="ls-stat-card__hint">{hint}</div> : null}
    </article>
  );
}
