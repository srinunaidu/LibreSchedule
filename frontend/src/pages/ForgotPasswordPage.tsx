// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { strings } from "../i18n/strings";

export function ForgotPasswordPage() {
  return (
    <div className="ls-auth">
      <div className="ls-auth-card">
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
