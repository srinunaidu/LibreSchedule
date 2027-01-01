// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { setupApi, type PresetMeta, type SetupStatus } from "../api/setup";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { PageHeader } from "../components/PageHeader";
import { strings, t } from "../i18n/strings";

type Step = 1 | 2 | 3 | 4 | 5 | 6 | 7;

const w = strings.setupWizard;

const STEPS: Array<[Step, string]> = [
  [1, w.orgInfo],
  [2, w.site],
  [3, w.teamsRoles],
  [4, w.shifts],
  [5, w.preset],
  [6, w.adminAccount],
  [7, w.reviewFinish],
];

export function SetupWizardPage() {
  const nav = useNavigate();
  const { user } = useAuth();
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [step, setStep] = useState<Step>(1);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  const [orgName, setOrgName] = useState("LibreSchedule");
  const [timezone, setTimezone] = useState("UTC");
  const [siteCode, setSiteCode] = useState("MAIN");
  const [siteName, setSiteName] = useState("Main Site");
  const [teams, setTeams] = useState("GENERAL:General");
  const [roles, setRoles] = useState("STAFF:Staff");
  const [preset, setPreset] = useState("office-mon-fri");
  const [presets, setPresets] = useState<PresetMeta[]>([]);
  const [adminName, setAdminName] = useState(user?.display_name ?? "");

  useEffect(() => {
    void setupApi.status().then((r) => {
      if (r.ok) setStatus(r.data);
    });
  }, []);
  useEffect(() => {
    void setupApi.presets().then((r) => {
      if (r.ok) setPresets(r.data.items);
    });
  }, []);
  useEffect(() => {
    if (user?.display_name) setAdminName(user.display_name);
  }, [user?.display_name]);

  function parseNamed(s: string): Array<{ code: string; name: string }> {
    return s
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean)
      .map((pair) => {
        const [code, ...rest] = pair.split(":");
        return { code: code.trim(), name: (rest.join(":") || code).trim() };
      });
  }

  async function onSkip() {
    setBusy(true);
    setErr(null);
    const r = await setupApi.complete();
    setBusy(false);
    if (!r.ok) {
      setErr(r.error.detail ?? r.error.code);
      return;
    }
    nav("/dashboard", { replace: true });
  }

  async function onFinish() {
    setBusy(true);
    setErr(null);
    const teamItems = parseNamed(teams).map((item) => ({
      site_code: siteCode,
      code: item.code,
      name: item.name,
    }));
    const roleItems = parseNamed(roles);
    const payload = {
      preset_code: preset || undefined,
      org: { name: orgName, default_timezone: timezone, brand_name: null },
      site: { code: siteCode, name: siteName, timezone, address: null },
      teams: teamItems,
      job_roles: roleItems,
      admin_profile: { display_name: adminName },
      settings: {
        org: { name: orgName, default_timezone: timezone, brand_name: null },
        workweek: { week_start: "mon", workdays: [1, 2, 3, 4, 5] },
      },
    };
    const r = await setupApi.wizard(payload);
    setBusy(false);
    if (!r.ok) {
      setErr(r.error.detail ?? r.error.code);
      return;
    }
    setDone(
      t(w.setupComplete, {
        created: r.data.created,
        updated: r.data.updated,
        skipped: r.data.skipped,
      }),
    );
    window.setTimeout(() => nav("/dashboard", { replace: true }), 800);
  }

  const canNext = () => {
    if (step === 1) return Boolean(orgName.trim() && timezone.trim());
    if (step === 2) return Boolean(siteCode.trim() && siteName.trim() && timezone.trim());
    if (step === 6) return adminName.trim().length > 0;
    return true;
  };

  return (
    <div className="ls-wizard-layout">
      <PageHeader title={w.title} description={w.intro} />

      {status?.configured ? <Alert kind="info">{w.alreadyConfigured}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}
      {done ? <Alert kind="success">{done}</Alert> : null}

      <ol className="ls-stepper" aria-label={w.title}>
        {STEPS.map(([n, label]) => (
          <li key={n} className="ls-stepper__item">
            <button
              className="ls-stepper__button"
              type="button"
              onClick={() => setStep(n)}
              aria-current={n === step ? "step" : undefined}
            >
              <span className="ls-stepper__num" aria-hidden="true">
                {n}
              </span>
              {label}
            </button>
          </li>
        ))}
      </ol>

      <div className="ls-panel">
        <div className="ls-panel__header">
          <div>
            <p className="ls-eyebrow ls-mb-1">
              {t(w.stepOf, { step, total: STEPS.length })}
            </p>
            <h2 className="ls-panel__title">{STEPS[step - 1][1]}</h2>
          </div>
        </div>

        {step === 1 ? (
          <div className="ls-form">
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-org-name">
                {w.orgName}
              </label>
              <input
                id="wizard-org-name"
                className="ls-input"
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
              />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-timezone">
                {w.defaultTimezone}
              </label>
              <input
                id="wizard-timezone"
                className="ls-input"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
            </div>
          </div>
        ) : null}

        {step === 2 ? (
          <div className="ls-form">
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-site-code">
                {w.siteCode}
              </label>
              <input
                id="wizard-site-code"
                className="ls-input"
                value={siteCode}
                onChange={(e) => setSiteCode(e.target.value)}
              />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-site-name">
                {w.siteName}
              </label>
              <input
                id="wizard-site-name"
                className="ls-input"
                value={siteName}
                onChange={(e) => setSiteName(e.target.value)}
              />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-site-tz">
                {w.siteTimezone}
              </label>
              <input
                id="wizard-site-tz"
                className="ls-input"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
            </div>
          </div>
        ) : null}

        {step === 3 ? (
          <div className="ls-form">
            <p className="ls-muted">
              {w.teamsRolesHint} <code>{w.teamsRolesExample}</code> {w.pairs}
            </p>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-teams">
                {w.teams}
              </label>
              <input
                id="wizard-teams"
                className="ls-input"
                value={teams}
                onChange={(e) => setTeams(e.target.value)}
              />
            </div>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-roles">
                {w.jobRoles}
              </label>
              <input
                id="wizard-roles"
                className="ls-input"
                value={roles}
                onChange={(e) => setRoles(e.target.value)}
              />
            </div>
          </div>
        ) : null}

        {step === 4 ? (
          <div className="ls-form">
            <p className="ls-muted">{w.shiftsHint}</p>
          </div>
        ) : null}

        {step === 5 ? (
          <div className="ls-form">
            <p className="ls-muted">{w.presetHint}</p>
            {presets.map((p) => (
              <label key={p.code} className="ls-radio-card">
                <input
                  type="radio"
                  name="preset"
                  value={p.code}
                  checked={preset === p.code}
                  onChange={() => setPreset(p.code)}
                />
                <span>
                  <strong>{p.name}</strong>
                  <small>{p.description}</small>
                </span>
              </label>
            ))}
            <label className="ls-radio-card">
              <input
                type="radio"
                name="preset"
                value=""
                checked={preset === ""}
                onChange={() => setPreset("")}
              />
              <span>
                <strong>{w.noPreset}</strong>
                <small>{w.noPresetHint}</small>
              </span>
            </label>
          </div>
        ) : null}

        {step === 6 ? (
          <div className="ls-form">
            <p className="ls-muted">{w.adminHint}</p>
            <div className="ls-field">
              <label className="ls-label" htmlFor="wizard-admin-name">
                {w.displayName}
              </label>
              <input
                id="wizard-admin-name"
                className="ls-input"
                value={adminName}
                onChange={(e) => setAdminName(e.target.value)}
              />
            </div>
          </div>
        ) : null}

        {step === 7 ? (
          <div>
            <p className="ls-muted ls-mb-4">{w.reviewSummary}</p>
            <dl className="ls-detail-grid">
              <div>
                <dt>{w.orgInfo}</dt>
                <dd>
                  {orgName} ({timezone})
                </dd>
              </div>
              <div>
                <dt>{w.site}</dt>
                <dd>
                  {siteCode} — {siteName}
                </dd>
              </div>
              <div>
                <dt>{w.teams}</dt>
                <dd>{teams || w.none}</dd>
              </div>
              <div>
                <dt>{w.jobRoles}</dt>
                <dd>{roles || w.none}</dd>
              </div>
              <div>
                <dt>{w.preset}</dt>
                <dd>{preset || w.none}</dd>
              </div>
              <div>
                <dt>{w.adminAccount}</dt>
                <dd>{adminName}</dd>
              </div>
            </dl>
          </div>
        ) : null}

        <div className="ls-wizard-actions ls-mt-4">
          <button
            className="ls-button ls-button--secondary"
            type="button"
            onClick={() => setStep((s) => Math.max(1, s - 1) as Step)}
            disabled={step === 1}
          >
            {w.back}
          </button>
          {step < 7 ? (
            <button
              className="ls-button ls-button--primary"
              type="button"
              onClick={() => setStep((s) => Math.min(7, s + 1) as Step)}
              disabled={!canNext()}
            >
              {w.next}
            </button>
          ) : (
            <button
              className="ls-button ls-button--primary"
              type="button"
              onClick={() => void onFinish()}
              disabled={busy}
            >
              {busy ? w.applying : w.finish}
            </button>
          )}
          <button
            className="ls-button ls-button--ghost"
            type="button"
            onClick={() => void onSkip()}
            disabled={busy}
          >
            {w.skip}
          </button>
        </div>
      </div>
    </div>
  );
}
