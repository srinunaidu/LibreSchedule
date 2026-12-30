// SPDX-License-Identifier: Apache-2.0
import { Link, Navigate } from "react-router";

import { asRoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { strings } from "../i18n/strings";

export function HomePage() {
  const { user, status } = useAuth();

  if (status === "loading") {
    return (
      <div className="ls-shell-loader" role="status">
        <span className="ls-visually-hidden">{strings.common.loading}</span>
      </div>
    );
  }

  if (user) {
    return <Navigate to={roleHome(asRoleCode(user.role_code))} replace />;
  }

  return (
    <main className="ls-public-page" id="main-content">
      <div className="ls-public-card">
        <p className="ls-eyebrow">{strings.app.name}</p>
        <h1 className="ls-public-title">{strings.home.headline}</h1>
        <p className="ls-public-lead">{strings.home.intro}</p>

        <div className="ls-public-cta-row">
          <Link className="ls-button ls-button--primary" to="/signin">
            {strings.home.signInCta}
          </Link>
          <Link className="ls-button ls-button--secondary" to="/signup">
            {strings.home.requestAccessCta}
          </Link>
        </div>

        <div className="ls-feature-grid" aria-label={strings.home.headline}>
          <article className="ls-feature-card">
            <h2 className="ls-feature-card__title">{strings.home.featureForecastTitle}</h2>
            <p className="ls-feature-card__body">{strings.home.featureForecastBody}</p>
          </article>
          <article className="ls-feature-card">
            <h2 className="ls-feature-card__title">{strings.home.featureScheduleTitle}</h2>
            <p className="ls-feature-card__body">{strings.home.featureScheduleBody}</p>
          </article>
          <article className="ls-feature-card">
            <h2 className="ls-feature-card__title">{strings.home.featureEssTitle}</h2>
            <p className="ls-feature-card__body">{strings.home.featureEssBody}</p>
          </article>
          <article className="ls-feature-card">
            <h2 className="ls-feature-card__title">{strings.home.featureReportsTitle}</h2>
            <p className="ls-feature-card__body">{strings.home.featureReportsBody}</p>
          </article>
        </div>

        <ul className="ls-trust-list" aria-label={strings.app.name}>
          <li>{strings.home.trustOpenSource}</li>
          <li>{strings.home.trustSelfHosted}</li>
          <li>{strings.home.trustData}</li>
          <li>{strings.home.trustNoPayroll}</li>
        </ul>
      </div>
    </main>
  );
}
