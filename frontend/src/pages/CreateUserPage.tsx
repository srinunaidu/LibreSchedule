// SPDX-License-Identifier: Apache-2.0
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { api, ROLES, type RoleCode } from "../api";
import { Alert } from "../components/Alert";
import { ErrorSummary, type FieldError } from "../components/ErrorSummary";
import { LinkPanel } from "../components/LinkPanel";
import { strings, t } from "../i18n/strings";
import { formatDateTime, tokenLink } from "../lib/link";
import { roleLabel } from "../lib/roles";

export function CreateUserPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState<RoleCode>("analyst");
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldError[]>([]);
  const [banner, setBanner] = useState<string | null>(null);
  const [issued, setIssued] = useState<{ url: string; expiresAt: string; email: string } | null>(
    null,
  );

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBanner(null);
    const errors: FieldError[] = [];
    if (!email.trim()) {
      errors.push({ field: "create-email", message: strings.users.emailLabel });
    }
    if (errors.length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors([]);
    setSubmitting(true);
    try {
      const created = await api.createUser({
        email: email.trim(),
        display_name: displayName.trim() || null,
        role_code: role,
      });
      if (!created.ok) {
        if (created.error.code === "email_exists") {
          setBanner(strings.users.emailExists);
        } else {
          setBanner(created.error.detail);
        }
        return;
      }
      const invited = await api.inviteUser(created.data.id);
      if (!invited.ok) {
        setBanner(invited.error.detail);
        return;
      }
      setIssued({
        email: created.data.email,
        url: tokenLink("invite", invited.data.token),
        expiresAt: invited.data.expires_at,
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="ls-page-stack">
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.users.createUser}</h2>
          <p className="ls-page-header__desc">{strings.users.description}</p>
        </div>
        <Link className="ls-button ls-button--secondary" to="/users">
          {strings.users.backToList}
        </Link>
      </header>

      {banner ? <Alert kind="error">{banner}</Alert> : null}

      {issued ? (
        <>
          <Alert kind="success">{t(strings.users.created, { email: issued.email })}</Alert>
          <LinkPanel
            value={issued.url}
            intro={strings.users.inviteLinkIntro}
            expiry={t(strings.users.expiresAt, { date: formatDateTime(issued.expiresAt) })}
          />
          <button className="ls-button" type="button" onClick={() => navigate("/users")}>
            {strings.users.backToList}
          </button>
        </>
      ) : (
        <form className="ls-panel ls-form" onSubmit={onSubmit} noValidate>
          <ErrorSummary errors={fieldErrors} />
          <div className="ls-field">
            <label className="ls-label" htmlFor="create-email">
              {strings.users.emailLabel}
            </label>
            <input
              className="ls-input"
              id="create-email"
              type="email"
              autoComplete="off"
              value={email}
              aria-invalid={fieldErrors.some((e) => e.field === "create-email")}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="create-name">
              {strings.users.nameLabel}
            </label>
            <input
              className="ls-input"
              id="create-name"
              type="text"
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="create-role">
              {strings.users.roleLabel}
            </label>
            <select
              className="ls-select"
              id="create-role"
              value={role}
              onChange={(event) => setRole(event.target.value as RoleCode)}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {roleLabel(r)}
                </option>
              ))}
            </select>
          </div>
          <button className="ls-button" type="submit" disabled={submitting}>
            {strings.users.createUser}
          </button>
        </form>
      )}
    </div>
  );
}
