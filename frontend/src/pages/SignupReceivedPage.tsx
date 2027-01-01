// SPDX-License-Identifier: Apache-2.0
import { Link, Navigate, useParams } from "react-router";

import { asRoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { PageLoader, roleHome } from "../auth/guards";
import { BrandLogo } from "../components/Brand";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

export function SignupReceivedPage() {
  useRobotsMeta("noindex,nofollow");
  const { requestId } = useParams();
  const { user, status } = useAuth();

  if (status === "loading") {
    return <PageLoader />;
  }
  if (user) {
    return <Navigate to={roleHome(asRoleCode(user.role_code))} replace />;
  }

  return (
    <main className="ls-public-page" id="main-content">
      <div className="ls-public-card ls-public-card--narrow">
        <BrandLogo tone="light" className="ls-public-logo" />
        <h1 className="ls-public-title">{strings.signupReceived.title}</h1>
        <p className="ls-public-lead">{strings.signupReceived.heading}</p>
        <p>{strings.signupReceived.body}</p>
        {requestId ? (
          <p className="ls-reference">
            <span className="ls-reference__label">{strings.signupReceived.referenceLabel}:</span>{" "}
            <span className="ls-reference__value">{requestId}</span>
          </p>
        ) : null}
        <p className="ls-muted">{strings.signupReceived.emailNote}</p>
        <p className="ls-muted">
          {strings.signupReceived.discordPrompt}{" "}
          <a
            className="ls-inline-link"
            href={strings.signupReceived.discordUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            {strings.signupReceived.discordLink}
          </a>
        </p>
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
