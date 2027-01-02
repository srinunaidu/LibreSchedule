// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { meApi, type MeProfile } from "../api/me";
import { FairnessCard } from "../components/FairnessCard";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function ProfilePage() {
  const [profile, setProfile] = useState<MeProfile | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    (async () => {
      const res = await meApi.getProfile();
      if (res.ok) {
        setProfile(res.data);
        setDisplayName(res.data.display_name ?? "");
      } else {
        setError(res.error.detail ?? strings.profile.saveError);
      }
      setLoading(false);
    })();
  }, []);

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaved(false);
    const res = await meApi.updateProfile({ display_name: displayName || null });
    setSaving(false);
    if (res.ok) {
      setProfile(res.data);
      setSaved(true);
    } else {
      setError(res.error.detail ?? strings.profile.saveError);
    }
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.profile.title} description={strings.profile.subtitle} />

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {saved ? <div className="ls-alert ls-alert--success" role="status">{strings.profile.saved}</div> : null}

      <section className="ls-panel">
        {loading ? (
          <LoadingState label={strings.common.loading} />
        ) : profile ? (
          <form onSubmit={(e) => void onSave(e)} className="ls-form" style={{ maxWidth: 520 }}>
            <div className="ls-field">
              <label className="ls-label" htmlFor="profile-email">{strings.profile.email}</label>
              <input id="profile-email" className="ls-input" value={profile.email} disabled readOnly />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="profile-role">{strings.profile.role}</label>
              <input id="profile-role" className="ls-input" value={profile.role_code} disabled readOnly />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="profile-display-name">{strings.profile.displayName}</label>
              <input
                id="profile-display-name"
                className="ls-input"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                maxLength={255}
              />
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="submit" className="ls-button ls-button--primary" disabled={saving}>
                {strings.profile.save}
              </button>
            </div>
          </form>
        ) : null}
      </section>

      <FairnessCard />

      <section className="ls-panel">
        <div className="ls-panel__header">
          <div>
            <h3 className="ls-panel__title">{strings.profile.passwordTitle}</h3>
            <p className="ls-panel__subtitle">{strings.profile.passwordBody}</p>
          </div>
        </div>
        <Link className="ls-button ls-button--secondary" to="/change-password">
          {strings.profile.changePassword}
        </Link>
      </section>
    </div>
  );
}
