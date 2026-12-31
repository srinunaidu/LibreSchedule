// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  actions?: ReactNode;
}

export function PageHeader({ title, description, actions }: PageHeaderProps) {
  return (
    <header className="ls-page-header">
      <div>
        <h2 className="ls-page-header__title">{title}</h2>
        {description ? <p className="ls-page-header__desc">{description}</p> : null}
      </div>
      {actions ? <div className="ls-page-header__actions">{actions}</div> : null}
    </header>
  );
}
