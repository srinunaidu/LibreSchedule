// SPDX-License-Identifier: Apache-2.0
import { FormEvent, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";

import { asRoleCode } from "../api";
import { api } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { ErrorSummary, type FieldError } from "../components/ErrorSummary";
import { strings } from "../i18n/strings";

export function SignupPage() {
  const { user, status } = useAuth();
  const navigate = useNavigate();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [submitting, setSubmitting] = useState(false);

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

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const nextErrors: FieldError[] = [];
    if (!displayName.trim()) nextErrors.push({ field: "signup-name", message: strings.signup.nameRequired });
    if (!email.trim()) nextErrors.push({ field: "signup-email", message: strings.signup.emailRequired });
    if (!password) nextErrors.push({ field: "signup-password", message: strings.signup.passwordRequired });
    if (password && password.length < 12) nextErrors.push({ field: "signup-password", message: strings.signup.passwordTooShort });
    if (password !== confirmPassword) nextErrors.push({ field: "signup-password-confirm", message: strings.signup.passwordMismatch });
    if (nextErrors.length > 0) {
      setErrors(nextErrors);
      return;
    }
    setErrors([]);
    setSubmitting(true);
    try {
      const res = await api.signup({
        email: email.trim(),
        display_name: displayName.trim(),
        password,
      });
      if (res.ok) {
        navigate(`/signup/received/${res.data.request_id}`, { replace: true });
        return;
      }
      if (res.status === 429) {
        setErrors([{ field: "signup-email", message: strings.signup.rateLimited }]);
      } else if (res.status === 422) {
        const detail = res.error.detail || strings.signup.genericError;
        if (detail.toLowerCase().includes("common")) {
          setErrors([{ field: "signup-password", message: strings.signup.passwordTooCommon }]);
        } else if (detail.toLowerCase().includes("at least")) {
          setErrors([{ field: "signup-password", message: strings.signup.passwordTooShort }]);
        } else {
          setErrors([{ field: "signup-email", message: detail }]);
        }
      } else {
        setErrors([{ field: "signup-email", message: strings.signup.genericError }]);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="ls-public-page" id="main-content">
      <div className="ls-public-card ls-public-card--narrow">
        <p className="ls-eyebrow">{strings.app.name}</p>
        <h1 className="ls-public-title">{strings.signup.title}</h1>
        <p className="ls-public-lead">{strings.signup.subtitle}</p>

        <ErrorSummary errors={errors} />

        <form className="ls-form-stack" onSubmit={onSubmit} noValidate>
          <div className="ls-field">
            <label htmlFor="signup-name">{strings.signup.nameLabel}</label>
            <input
              id="signup-name"
              name="display_name"
              type="text"
              autoComplete="name"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
              maxLength={120}
              aria-invalid={errors.some((err) => err.field === "signup-name")}
            />
          </div>

          <div className="ls-field">
            <label htmlFor="signup-email">{strings.signup.emailLabel}</label>
            <input
              id="signup-email"
              name="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              maxLength={254}
              aria-invalid={errors.some((err) => err.field === "signup-email")}
            />
          </div>

          <div className="ls-field">
            <label htmlFor="signup-password">{strings.signup.passwordLabel}</label>
            <input
              id="signup-password"
              name="password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={12}
              aria-invalid={errors.some((err) => err.field === "signup-password")}
              aria-describedby="signup-password-hint"
            />
            <p className="ls-field-hint" id="signup-password-hint">{strings.signup.passwordHint}</p>
          </div>

          <div className="ls-field">
            <label htmlFor="signup-password-confirm">{strings.signup.confirmPasswordLabel}</label>
            <input
              id="signup-password-confirm"
              name="password_confirm"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
              minLength={12}
              aria-invalid={errors.some((err) => err.field === "signup-password-confirm")}
            />
          </div>

          <div className="ls-form-actions">
            <button className="ls-button ls-button--block" type="submit" disabled={submitting}>
              {submitting ? strings.signup.submitting : strings.signup.submit}
            </button>
          </div>
        </form>

        <p className="ls-auth-footer__note ls-auth-footer__note--left">
          {strings.signup.haveAccount}{" "}
          <Link className="ls-inline-link" to="/signin">
            {strings.signup.signInLink}
          </Link>
        </p>
      </div>
    </main>
  );
}
