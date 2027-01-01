// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { BrandLogo } from "../components/Brand";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

export function ForgotPasswordPage() {
  useRobotsMeta("noindex,nofollow");
  return (
    <div className="ls-auth">
      <div className="ls-auth-card">
        <BrandLogo tone="light" className="ls-auth-logo" />
        <h1 className="ls-title">{strings.forgotPassword.title}</h1>
        <p className="ls-subtitle">{strings.forgotPassword.message}</p>
        <div className="ls-auth-footer">
          <Link className="ls-button ls-button--ghost" to="/signin">
            {strings.forgotPassword.backToSignIn}
          </Link>
        </div>
      </div>
    </div>
  );
}
