// SPDX-License-Identifier: Apache-2.0
import { Link, Navigate, useParams } from "react-router";

import { asRoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { strings } from "../i18n/strings";

export function SignupReceivedPage() {
  const { requestId } = useParams();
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
      <div className="ls-public-card ls-public-card--narrow">
        <p className="ls-eyebrow">{strings.app.name}</p>
        <h1 className="ls-public-title">{strings.signupReceived.title}</h1>
        <p className="ls-public-lead">{strings.signupReceived.heading}</p>
        <p>{strings.signupReceived.body}</p>
        {requestId ? (
          <p className="ls-reference">
            <span className="ls-reference__label">{strings.signupReceived.referenceLabel}:</span>{" "}
            <span className="ls-reference__value">{requestId}</span>
          </p>
        ) : null}
        <p className="ls-muted">{strings.signupReceived.noEmail}</p>
        <div className="ls-public-cta-row ls-public-cta-row--spaced">
          <Link className="ls-button" to="/signin">
            {strings.signupReceived.signIn}
          </Link>
          <Link className="ls-button ls-button--secondary" to="/">
            {strings.signupReceived.home}
          </Link>
        </div>
      </div>
    </main>
  );
}
