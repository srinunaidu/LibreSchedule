// SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";
import { Link } from "react-router";

import { BrandLogo } from "./Brand";
import { strings } from "../i18n/strings";

export function PublicInfoShell({ children }: { children: ReactNode }) {
  return (
    <div className="ls-public-page">
      <div className="ls-public-card ls-public-card--wide">
        <header className="ls-flex-between ls-mb-4">
          <Link className="ls-brand-link" to="/" aria-label={strings.app.name}>
            <BrandLogo tone="light" className="ls-public-logo" />
          </Link>
          <nav className="ls-flex-row" aria-label={strings.app.name}>
            <Link className="ls-inline-link" to="/">{strings.app.name}</Link>
            <Link className="ls-inline-link" to="/compare">{strings.landing.navCompare}</Link>
            <Link className="ls-inline-link" to="/docs">{strings.landing.navDocs}</Link>
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/signin">{strings.landing.navSignIn}</Link>
          </nav>
        </header>
        <main id="main-content">{children}</main>
        <footer className="ls-flex-row ls-mt-4" style={{ borderTop: "1px solid var(--ls-border)", paddingTop: 12 }}>
          <Link className="ls-inline-link" to="/">{strings.compare.backHome}</Link>
          <Link className="ls-inline-link" to="/compare">{strings.landing.navCompare}</Link>
          <Link className="ls-inline-link" to="/docs">{strings.landing.navDocs}</Link>
          <span className="ls-muted">{strings.landing.footerLicense}</span>
        </footer>
      </div>
    </div>
  );
}
