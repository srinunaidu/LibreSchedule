// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { asRoleCode } from "../api";
import { roleHome } from "../auth/guards";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { BrandLogo } from "../components/Brand";
import { ErrorSummary, type FieldError } from "../components/ErrorSummary";
import { strings, t } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

/** Validate and normalise a return path so we never navigate off-origin. */
function safeNext(next: string | null): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//")) {
    return null;
  }
  return next;
}

export function SignInPage() {
  useRobotsMeta("noindex,nofollow");
  const { signIn, sessionExpired, clearSessionExpired } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldError[]>([]);
  const [banner, setBanner] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  const next = safeNext(searchParams.get("next"));

  useEffect(() => {
    if (sessionExpired) {
      setBanner(strings.signIn.sessionExpired);
      clearSessionExpired();
    }
  }, [sessionExpired, clearSessionExpired]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBanner(null);
    const errors: FieldError[] = [];
    if (!email.trim()) {
      errors.push({ field: "signin-email", message: strings.signIn.emailLabel });
    }
    if (!password) {
      errors.push({ field: "signin-password", message: strings.signIn.passwordLabel });
    }
    if (errors.length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors([]);
    setSubmitting(true);
    try {
      const result = await signIn(email.trim(), password);
      if (result.ok) {
        const destination =
          result.user.must_change_password
            ? "/change-password"
            : next ?? roleHome(asRoleCode(result.user.role_code));
        navigate(destination, { replace: true });
        return;
      }
      if (result.problem.code === "account_locked") {
        setBanner(strings.signIn.accountLocked);
      } else if (result.problem.code === "rate_limited") {
        const minutes = Math.max(1, Math.ceil((result.retryAfter ?? 0) / 60));
        setBanner(
          result.retryAfter && result.retryAfter >= 60
            ? t(strings.signIn.rateLimitedMinutes, { n: minutes })
            : strings.signIn.rateLimited,
        );
      } else {
        setBanner(strings.signIn.invalidCredentials);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="ls-auth">
      <div className="ls-auth-card">
        <BrandLogo tone="light" className="ls-auth-logo" />
        <h1 className="ls-title">{strings.signIn.title}</h1>
        <p className="ls-subtitle">{strings.signIn.subtitle}</p>

        {banner ? <Alert kind="error">{banner}</Alert> : null}

        <form className="ls-form" onSubmit={onSubmit} noValidate>
          <ErrorSummary errors={fieldErrors} />
          <div className="ls-field">
            <label className="ls-label" htmlFor="signin-email">
              {strings.signIn.emailLabel}
            </label>
            <input
              className="ls-input"
              id="signin-email"
              ref={emailRef}
              type="email"
              autoComplete="email"
              value={email}
              aria-invalid={fieldErrors.some((e) => e.field === "signin-email")}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="ls-field">
            <div className="ls-field__label-row">
              <label className="ls-label" htmlFor="signin-password">
                {strings.signIn.passwordLabel}
              </label>
              <button
                className="ls-password-toggle"
                type="button"
                onClick={() => setShowPassword((show) => !show)}
                aria-pressed={showPassword}
              >
                {showPassword ? strings.signIn.hidePassword : strings.signIn.showPassword}
              </button>
            </div>
            <input
              className="ls-input"
              id="signin-password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              aria-invalid={fieldErrors.some((e) => e.field === "signin-password")}
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
          <button className="ls-button ls-button--block" type="submit" disabled={submitting}>
            {strings.signIn.submit}
          </button>
        </form>

        <div className="ls-auth-footer">
          <Link className="ls-auth-footer__link" to="/forgot-password">
            {strings.signIn.forgotPassword}
          </Link>
          <p className="ls-auth-footer__note">
            {strings.signIn.needAccess}{" "}
            <Link className="ls-inline-link" to="/signup">
              {strings.signIn.requestAccess}
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
