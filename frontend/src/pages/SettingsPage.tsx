// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";

import { asRoleCode } from "../api";
import { settingsApi, type SettingRow } from "../api/settings";
import { setupApi } from "../api/setup";
import { smtpApi, type SmtpStatus } from "../api/smtp";
import { useAuth } from "../auth/AuthProvider";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings, t } from "../i18n/strings";
import { Link } from "react-router";

type KeyName =
  | "org"
  | "workweek"
  | "schedule.defaults"
  | "forecast.defaults"
  | "forecast.model_selection"
  | "overtime.rules"
  | "update_check"
  | "backup";

const KEYS: KeyName[] = [
  "org",
  "workweek",
  "schedule.defaults",
  "forecast.defaults",
  "forecast.model_selection",
  "overtime.rules",
  "update_check",
  "backup",
];

function sectionLabel(key: KeyName): string {
  const s = strings.settingsPage.sections;
  switch (key) {
    case "org":
      return s.org;
    case "workweek":
      return s.workweek;
    case "schedule.defaults":
      return s.scheduleDefaults;
    case "forecast.defaults":
      return s.forecastDefaults;
    case "forecast.model_selection":
      return s.forecastModelSelection;
    case "overtime.rules":
      return s.overtimeRules;
    case "update_check":
      return s.updateCheck;
    case "backup":
      return s.backup;
  }
}

function parseWorkdays(raw: string): number[] | null {
  const parts = raw
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p.length > 0);
  if (parts.length === 0) return null;
  const nums = parts.map((p) => Number(p));
  if (nums.some((n) => !Number.isInteger(n))) return null;
  return nums;
}

function fieldError(problem: any): string {
  const t = strings.settingsPage;
  const errs = problem?.errors;
  if (Array.isArray(errs) && errs.length > 0) {
    const first = errs[0];
    if (first && typeof first.field === "string" && typeof first.message === "string") {
      return `${first.field}: ${first.message}`;
    }
  }
  return t.unknownFieldError;
}

function SectionCard({
  row,
  isAdmin,
  onSaved,
}: {
  row: SettingRow;
  isAdmin: boolean;
  onSaved: (next: SettingRow) => void;
}) {
  const copy = strings.settingsPage;
  const t = copy;
  const key = row.key as KeyName;
  const [draft, setDraft] = useState<Record<string, any>>(row.value || {});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setDraft(row.value || {});
    setError(null);
    setNotice(null);
  }, [row.key, row.value]);

  function setField(name: string, value: any) {
    setDraft((d) => ({ ...d, [name]: value }));
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    const value: Record<string, any> = { ...draft };
    // Normalize workdays string->array if user typed.
    if (key === "workweek" && typeof value.workdays === "string") {
      const parsed = parseWorkdays(value.workdays);
      if (!parsed) {
        setError(t.unknownFieldError);
        setSaving(false);
        return;
      }
      value.workdays = parsed;
    }
    if (key === "forecast.model_selection") {
      for (const mapField of ["sites", "teams"] as const) {
        if (typeof value[mapField] === "string") {
          const raw = String(value[mapField]).trim();
          if (!raw) {
            value[mapField] = {};
          } else {
            try {
              const parsed = JSON.parse(raw);
              if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                setError(`${mapField}: must be a JSON object`);
                setSaving(false);
                return;
              }
              value[mapField] = parsed;
            } catch {
              setError(`${mapField}: invalid JSON`);
              setSaving(false);
              return;
            }
          }
        }
      }
      if (typeof value.global_model_id === "string") value.global_model_id = value.global_model_id.trim();
    }
    // Coerce numeric fields
    const intFields = ["horizon_weeks", "publish_lead_days", "solver_time_cap_seconds", "retention_days"];
    for (const f of intFields) {
      if (f in value && value[f] !== "" && value[f] !== null && value[f] !== undefined) {
        const n = Number(value[f]);
        if (!Number.isNaN(n)) value[f] = n;
      }
    }
    const floatFields = ["fixed_hours", "daily_hours"];
    for (const f of floatFields) {
      if (f in value) {
        if (value[f] === "" || value[f] === null || value[f] === undefined) {
          delete value[f];
        } else {
          const n = Number(value[f]);
          if (!Number.isNaN(n)) value[f] = n;
        }
      }
    }
    // booleans
    for (const f of ["seventh_day", "enabled"]) {
      if (f in value && typeof value[f] !== "boolean") {
        value[f] = value[f] === "true" || value[f] === true;
      }
    }
    // empty optional strings -> null/omit
    for (const f of ["default_timezone", "brand_name", "repo", "path"]) {
      if (f in value && value[f] === "") value[f] = null;
    }

    const res = await settingsApi.update(key, value);
    if (res.ok) {
      setNotice(copy.saved);
      onSaved(res.data);
    } else {
      setError(fieldError((res.error as any)));
    }
    setSaving(false);
  }

  const disabled = !isAdmin;
  const f = strings.settingsPage.fields;

  return (
    <form className="ls-panel ls-form" onSubmit={save}>
      <h2 className="ls-panel__title">{sectionLabel(key)}</h2>
      {key === "org" && (
        <div className="form-grid">
          <label>
            {f.name}
            <input value={draft.name ?? ""} onChange={(e) => setField("name", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.default_timezone}
            <input
              value={draft.default_timezone ?? ""}
              onChange={(e) => setField("default_timezone", e.target.value)}
              disabled={disabled}
            />
          </label>
          <label>
            {f.brand_name}
            <input
              value={draft.brand_name ?? ""}
              onChange={(e) => setField("brand_name", e.target.value)}
              disabled={disabled}
            />
          </label>
        </div>
      )}
      {key === "workweek" && (
        <div className="form-grid">
          <label>
            {f.week_start}
            <input value={draft.week_start ?? "mon"} onChange={(e) => setField("week_start", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.workdays}
            <input
              value={Array.isArray(draft.workdays) ? draft.workdays.join(",") : (draft.workdays ?? "")}
              onChange={(e) => setField("workdays", e.target.value)}
              disabled={disabled}
            />
          </label>
        </div>
      )}
      {key === "schedule.defaults" && (
        <div className="form-grid">
          <label>
            {f.horizon_weeks}
            <input type="number" min={1} max={8} value={draft.horizon_weeks ?? ""} onChange={(e) => setField("horizon_weeks", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.publish_lead_days}
            <input type="number" min={0} max={30} value={draft.publish_lead_days ?? ""} onChange={(e) => setField("publish_lead_days", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.solver_time_cap_seconds}
            <input type="number" min={5} max={300} value={draft.solver_time_cap_seconds ?? ""} onChange={(e) => setField("solver_time_cap_seconds", e.target.value)} disabled={disabled} />
          </label>
        </div>
      )}
      {key === "forecast.defaults" && (
        <div className="form-grid">
          <label>
            {f.horizon_weeks}
            <input type="number" min={1} max={8} value={draft.horizon_weeks ?? ""} onChange={(e) => setField("horizon_weeks", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.method}
            <select value={draft.method ?? "dow_trend"} onChange={(e) => setField("method", e.target.value)} disabled={disabled}>
              <option value="dow_trend">{strings.settingsPage.values.dow_trend}</option>
              <option value="dow_median">{strings.settingsPage.values.dow_median}</option>
            </select>
          </label>
        </div>
      )}
      {key === "forecast.model_selection" && (
        <div className="form-grid">
          <label>
            {f.global_model_id}
            <input
              value={draft.global_model_id ?? ""}
              onChange={(e) => setField("global_model_id", e.target.value)}
              disabled={disabled}
            />
          </label>
          <label>
            {f.site_model_overrides}
            <textarea
              value={typeof draft.sites === "string" ? draft.sites : JSON.stringify(draft.sites ?? {}, null, 2)}
              onChange={(e) => setField("sites", e.target.value)}
              disabled={disabled}
              rows={3}
              placeholder='{"1":"dow_median_trend"}'
            />
          </label>
          <label>
            {f.team_model_overrides}
            <textarea
              value={typeof draft.teams === "string" ? draft.teams : JSON.stringify(draft.teams ?? {}, null, 2)}
              onChange={(e) => setField("teams", e.target.value)}
              disabled={disabled}
              rows={3}
              placeholder='{"1":"dow_median_trend"}'
            />
          </label>
        </div>
      )}
      {key === "overtime.rules" && (
        <div className="form-grid">
          <label>
            {f.weekly_hours_threshold}
            <select
              value={draft.weekly_hours_threshold ?? "contracted"}
              onChange={(e) => setField("weekly_hours_threshold", e.target.value)}
              disabled={disabled}
            >
              <option value="contracted">{strings.settingsPage.values.contracted}</option>
              <option value="fixed">{strings.settingsPage.values.fixed}</option>
            </select>
          </label>
          <label>
            {f.fixed_hours}
            <input type="number" step="0.25" min={0} max={168} value={draft.fixed_hours ?? ""} onChange={(e) => setField("fixed_hours", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.daily_hours}
            <input type="number" step="0.25" min={0} max={24} value={draft.daily_hours ?? ""} onChange={(e) => setField("daily_hours", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.seventh_day}
            <input
              type="checkbox"
              checked={Boolean(draft.seventh_day)}
              onChange={(e) => setField("seventh_day", e.target.checked)}
              disabled={disabled}
            />
          </label>
        </div>
      )}
      {key === "update_check" && (
        <div className="form-grid">
          <label>
            {f.enabled}
            <input
              type="checkbox"
              checked={Boolean(draft.enabled)}
              onChange={(e) => setField("enabled", e.target.checked)}
              disabled={disabled}
            />
          </label>
          <label>
            {f.repo}
            <input value={draft.repo ?? ""} onChange={(e) => setField("repo", e.target.value)} disabled={disabled} />
          </label>
        </div>
      )}
      {key === "backup" && (
        <div className="form-grid">
          <label>
            {f.retention_days}
            <input type="number" min={1} max={365} value={draft.retention_days ?? ""} onChange={(e) => setField("retention_days", e.target.value)} disabled={disabled} />
          </label>
          <label>
            {f.path}
            <input value={draft.path ?? ""} onChange={(e) => setField("path", e.target.value)} disabled={disabled} />
          </label>
        </div>
      )}

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}
      {isAdmin && (
        <div className="ls-form-actions">
          <button className="ls-button ls-button--primary" type="submit" disabled={saving}>
            {saving ? copy.saving : copy.save}
          </button>
        </div>
      )}
    </form>
  );
}

function SmtpSection() {
  const t = strings.settingsPage.smtp;
  const [status, setStatus] = useState<SmtpStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [toEmail, setToEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [testNotice, setTestNotice] = useState<string | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      setLoading(true);
      const res = await smtpApi.status();
      if (res.ok) {
        setStatus(res.data);
      } else {
        setLoadError(t.loadError);
      }
      setLoading(false);
    })();
  }, [t.loadError]);

  async function sendTest(e: React.FormEvent) {
    e.preventDefault();
    setSending(true);
    setTestNotice(null);
    setTestError(null);
    const res = await smtpApi.test(toEmail);
    if (res.ok) {
      setTestNotice(t.testSent);
    } else {
      const detail = (res.error as any)?.detail;
      setTestError(typeof detail === "string" && detail ? detail : t.testError);
    }
    setSending(false);
  }

  return (
    <div className="ls-panel ls-mb-4">
      <h2 className="ls-panel__title">{t.title}</h2>
      <p className="ls-panel__desc ls-mb-4">{t.intro}</p>

      {loading && <p>{t.loading}</p>}
      {loadError ? <div className="ls-alert ls-alert--error" role="alert">{loadError}</div> : null}
      {status && (
        <dl className="ls-detail-grid ls-mb-4">
          <div>
            <dt>{t.configured}</dt>
            <dd>{status.configured ? t.configured : t.notConfigured}</dd>
          </div>
          <div>
            <dt>{t.enabledLabel}</dt>
            <dd>{status.enabled ? t.enabledLabel : t.disabledLabel}</dd>
          </div>
          <div>
            <dt>{t.host}</dt>
            <dd>{status.host}</dd>
          </div>
          <div>
            <dt>{t.port}</dt>
            <dd>{String(status.port)}</dd>
          </div>
          <div>
            <dt>{t.from}</dt>
            <dd>{status.from}</dd>
          </div>
          <div>
            <dt>{t.tls}</dt>
            <dd>{status.tls ? t.enabledLabel : t.disabledLabel}</dd>
          </div>
        </dl>
      )}

      <form className="ls-form" onSubmit={sendTest}>
        <div className="ls-field">
          <label className="ls-label" htmlFor="smtp-test-to">
            {t.toLabel}
          </label>
          <input
            id="smtp-test-to"
            className="ls-input"
            type="email"
            value={toEmail}
            onChange={(e) => setToEmail(e.target.value)}
            placeholder={t.toPlaceholder}
            required
          />
        </div>
        {testError ? <div className="ls-alert ls-alert--error" role="alert">{testError}</div> : null}
        {testNotice ? <div className="ls-alert ls-alert--success" role="status">{testNotice}</div> : null}
        <div className="ls-form-actions">
          <button className="ls-button ls-button--primary" type="submit" disabled={sending || !toEmail}>
            {sending ? t.sending : t.sendTest}
          </button>
        </div>
      </form>
    </div>
  );
}

export function SettingsPage() {
  const { user } = useAuth();
  const isAdmin = user ? asRoleCode(user.role_code) === "admin" : false;
  const pageCopy = strings.settingsPage;
  const [rows, setRows] = useState<SettingRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);

  useEffect(() => {
    void (async () => {
      setLoading(true);
      const res = await settingsApi.list();
      if (res.ok) {
        setRows(res.data.items || []);
      } else {
        if ((res.error as any).status === 403) setForbidden(true);
        else setError(pageCopy.loadError);
      }
      setLoading(false);
    })();
  }, [pageCopy.loadError]);

  function onSaved(next: SettingRow) {
    setRows((prev) => prev.map((r) => (r.key === next.key ? next : r)));
  }

  // Ensure all known keys render even if API returns partial (defensive).
  const byKey = new Map(rows.map((r) => [r.key, r]));
  const ordered = KEYS.map((k) => byKey.get(k)).filter((r): r is SettingRow => Boolean(r));

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.settingsPage.title} description={strings.settingsPage.intro} />
      {!isAdmin && <p className="ls-muted" role="status">{pageCopy.readOnly}</p>}

      {loading && <LoadingState label={pageCopy.loading} />}
      {error && <ErrorState message={error} />}
      {forbidden && <ErrorState message={strings.errors.forbiddenTitle} />}

      {!loading && !forbidden && ordered.map((row) => (
        <SectionCard key={row.key} row={row} isAdmin={isAdmin} onSaved={onSaved} />
      ))}

      {isAdmin && !forbidden && <SmtpSection />}
      {isAdmin && !forbidden && <ConfigSection />}
    </div>
  );
}

function ConfigSection() {
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onExport() {
    setErr(null); setMsg(null);
    const r = await setupApi.exportConfig();
    if (!r.ok) { setErr(r.error.detail ?? r.error.code); return; }
    const blob = new Blob([JSON.stringify(r.data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "libreschedule-config.v1.json";
    a.click();
    URL.revokeObjectURL(a.href);
    setMsg(strings.setupConfig.exported);
  }

  async function onImport(e: React.ChangeEvent<HTMLInputElement>, dryRun: boolean) {
    const file = e.target.files?.[0];
    if (!file) return;
    setErr(null); setMsg(null); setBusy(true);
    try {
      const text = await file.text();
      const doc = JSON.parse(text);
      const r = dryRun ? await setupApi.validateConfig(doc) : await setupApi.applyConfig(doc, false);
      if (!r.ok) { setErr(r.error.detail ?? r.error.code); return; }
      const s = r.data;
      const label = dryRun ? strings.setupConfig.dryRunLabel : strings.setupConfig.applyLabel;
      const detail = t(strings.setupConfig.importResult, {
        created: s.created,
        updated: s.updated,
        skipped: s.skipped,
        errors: (s.errors || []).length,
      });
      setMsg(`${label}: ${detail}`);
    } catch (ex: any) {
      setErr(ex?.message ?? strings.setupConfig.invalidFile);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  return (
    <section className="ls-panel">
      <h2 className="ls-panel__title">{strings.setupConfig.title}</h2>
      <p className="ls-panel__desc ls-mb-4">{strings.setupConfig.intro}</p>
      <div className="ls-flex-row">
        <Link className="ls-button ls-button--primary" to="/setup">
          {strings.setupConfig.openWizard}
        </Link>
        <button className="ls-button ls-button--secondary" type="button" onClick={onExport}>
          {strings.setupConfig.export}
        </button>
        <label className="ls-button ls-button--secondary ls-file-label">
          {busy ? strings.setupConfig.working : strings.setupConfig.importDryRun}
          <input
            className="ls-hidden-file"
            type="file"
            accept="application/json,.json"
            onChange={(e) => void onImport(e, true)}
            disabled={busy}
          />
        </label>
        <label className="ls-button ls-button--secondary ls-file-label">
          {busy ? strings.setupConfig.working : strings.setupConfig.importApply}
          <input
            className="ls-hidden-file"
            type="file"
            accept="application/json,.json"
            onChange={(e) => void onImport(e, false)}
            disabled={busy}
          />
        </label>
      </div>
      {err ? <div className="ls-alert ls-alert--error ls-mt-4" role="alert">{err}</div> : null}
      {msg ? <div className="ls-alert ls-alert--success ls-mt-4" role="status">{msg}</div> : null}
    </section>
  );
}
