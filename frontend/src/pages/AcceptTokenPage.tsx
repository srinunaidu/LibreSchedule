// SPDX-License-Identifier: Apache-2.0
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";

import { api, asRoleCode } from "../api";
import { resetCsrfToken } from "../api/csrf";
import { meQueryKey } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { Alert } from "../components/Alert";
import { BrandLogo } from "../components/Brand";
import { ErrorSummary, type FieldError } from "../components/ErrorSummary";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

const MIN_LENGTH = 12;

export function AcceptTokenPage({ mode }: { mode: "invite" | "reset" }) {
  useRobotsMeta("noindex,nofollow");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldError[]>([]);
  const [banner, setBanner] = useState<string | null>(null);

  const copy = mode === "invite" ? strings.acceptInvite : strings.acceptReset;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBanner(null);

    const errors: FieldError[] = [];
    if (!token) {
      setBanner(copy.invalidToken);
      return;
    }
    if (!password) {
      errors.push({ field: "token-password", message: copy.newPasswordLabel });
    } else if (password.length < MIN_LENGTH) {
      errors.push({ field: "token-password", message: strings.changePassword.passwordTooShort });
    }
    if (errors.length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors([]);
    setSubmitting(true);
    try {
      const result =
        mode === "invite"
          ? await api.acceptInvite(token, password)
          : await api.acceptReset(token, password);
      if (result.ok) {
        resetCsrfToken();
        queryClient.setQueryData(meQueryKey, result.data.user);
        navigate(roleHome(asRoleCode(result.data.user.role_code)), { replace: true });
        return;
      }
      if (result.status === 401 && result.error.code === "invalid_token") {
        setBanner(copy.invalidToken);
      } else {
        setBanner(result.error.detail);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="ls-auth">
      <div className="ls-auth-card">
        <BrandLogo tone="light" className="ls-auth-logo" />
        <h1 className="ls-title">{copy.title}</h1>
        <p className="ls-subtitle">{copy.subtitle}</p>
        {banner ? <Alert kind="error">{banner}</Alert> : null}

        <form className="ls-form" onSubmit={onSubmit} noValidate>
          <ErrorSummary errors={fieldErrors} />
          <div className="ls-field">
            <label className="ls-label" htmlFor="token-password">
              {copy.newPasswordLabel}
            </label>
            <input
              className="ls-input"
              id="token-password"
              type="password"
              autoComplete="new-password"
              value={password}
              aria-invalid={fieldErrors.some((e) => e.field === "token-password")}
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
          <button className="ls-button" type="submit" disabled={submitting}>
            {copy.submit}
          </button>
        </form>
      </div>
    </div>
  );
}
