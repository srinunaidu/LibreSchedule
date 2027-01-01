// SPDX-License-Identifier: Apache-2.0
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";

import { api, asRoleCode, type Problem } from "../api";
import { resetCsrfToken } from "../api/csrf";
import { meQueryKey, useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { Alert } from "../components/Alert";
import { BrandLogo } from "../components/Brand";
import { ErrorSummary, type FieldError } from "../components/ErrorSummary";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

const MIN_LENGTH = 12;

export function ChangePasswordPage() {
  useRobotsMeta("noindex,nofollow");
  const { user } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [current, setCurrent] = useState("");
  const [nextPassword, setNextPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldError[]>([]);
  const [banner, setBanner] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBanner(null);

    const errors: FieldError[] = [];
    if (!current) {
      errors.push({ field: "cp-current", message: strings.changePassword.currentPasswordRequired });
    }
    if (!nextPassword) {
      errors.push({ field: "cp-new", message: strings.changePassword.newPasswordRequired });
    } else if (nextPassword.length < MIN_LENGTH) {
      errors.push({ field: "cp-new", message: strings.changePassword.passwordTooShort });
    }
    if (errors.length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors([]);
    setSubmitting(true);
    try {
      const result = await api.changePassword(current, nextPassword);
      if (result.ok) {
        resetCsrfToken(); // session rotated → CSRF token invalid
        queryClient.setQueryData(meQueryKey, result.data);
        navigate(roleHome(asRoleCode(result.data.role_code)), { replace: true });
        return;
      }
      setBanner(messageForProblem(result.error));
    } finally {
      setSubmitting(false);
    }
  }

  function messageForProblem(problem: Problem): string {
    if (problem.code === "invalid_credentials") {
      return strings.changePassword.currentIncorrect;
    }
    if (problem.code === "validation_error") {
      if (problem.detail.toLowerCase().includes("common")) {
        return strings.changePassword.passwordTooCommon;
      }
      return strings.changePassword.passwordTooShort;
    }
    return problem.detail;
  }

  return (
    <div className="ls-auth">
      <div className="ls-auth-card">
        <BrandLogo tone="light" className="ls-auth-logo" />
        <h1 className="ls-title">{strings.changePassword.title}</h1>
        {user?.must_change_password ? (
          <Alert kind="warning">{strings.changePassword.mustChangeBanner}</Alert>
        ) : null}
        {banner ? <Alert kind="error">{banner}</Alert> : null}

        <form className="ls-form" onSubmit={onSubmit} noValidate>
          <ErrorSummary errors={fieldErrors} />
          <div className="ls-field">
            <label className="ls-label" htmlFor="cp-current">
              {strings.changePassword.currentPasswordLabel}
            </label>
            <input
              className="ls-input"
              id="cp-current"
              type="password"
              autoComplete="current-password"
              value={current}
              aria-invalid={fieldErrors.some((e) => e.field === "cp-current")}
              onChange={(event) => setCurrent(event.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="cp-new">
              {strings.changePassword.newPasswordLabel}
            </label>
            <input
              className="ls-input"
              id="cp-new"
              type="password"
              autoComplete="new-password"
              value={nextPassword}
              aria-invalid={fieldErrors.some((e) => e.field === "cp-new")}
              onChange={(event) => setNextPassword(event.target.value)}
            />
          </div>
          <button className="ls-button" type="submit" disabled={submitting}>
            {strings.changePassword.submit}
          </button>
        </form>
      </div>
    </div>
  );
}
