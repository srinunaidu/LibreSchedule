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
  | "demand.defaults"
  | "forecast.defaults"
  | "forecast.model_selection"
  | "automation.defaults"
  | "reports.defaults"
  | "overtime.rules"
  | "update_check"
  | "backup"
  | "compliance";

const GROUPS: { id: string; label: string; keys: KeyName[] }[] = [
  { id: "org", label: strings.settingsPage.groups.organization, keys: ["org", "workweek"] },
  { id: "planning", label: strings.settingsPage.groups.planning, keys: ["schedule.defaults", "demand.defaults"] },
  { id: "forecast", label: strings.settingsPage.groups.forecasting, keys: ["forecast.defaults", "forecast.model_selection"] },
  { id: "automation", label: strings.settingsPage.groups.automation, keys: ["automation.defaults", "reports.defaults"] },
  { id: "system", label: strings.settingsPage.groups.system, keys: ["overtime.rules", "update_check", "backup"] },
  { id: "compliance", label: strings.settingsPage.groups.compliance, keys: ["compliance"] },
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
    case "demand.defaults":
      return s.demandDefaults;
    case "forecast.defaults":
      return s.forecastDefaults;
    case "forecast.model_selection":
      return s.forecastModelSelection;
    case "automation.defaults":
      return s.automationDefaults;
    case "reports.defaults":
      return s.reportsDefaults;
    case "overtime.rules":
      return s.overtimeRules;
    case "update_check":
      return s.updateCheck;
    case "backup":
      return s.backup;
    case "compliance":
      return s.compliance;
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

type MapEntry = { id: string; model: string };

function toMapEntries(v: unknown): MapEntry[] {
  if (!v || typeof v !== "object" || Array.isArray(v)) return [];
  return Object.entries(v as Record<string, unknown>).map(([id, model]) => ({
    id,
    model: typeof model === "string" ? model : "",
  }));
}

function fromMapEntries(entries: MapEntry[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const e of entries) {
    const id = e.id.trim();
    const model = e.model.trim();
    if (!id || !model) continue;
    out[id] = model;
  }
  return out;
}

function MapEditor({
  label,
  entries,
  onChange,
  disabled,
}: {
  label: string;
  entries: MapEntry[];
  onChange: (next: MapEntry[]) => void;
  disabled: boolean;
}) {
  const f = strings.settingsPage.fields;
  return (
    <fieldset className="ls-fieldset">
      <legend>{label}</legend>
      {entries.length === 0 && <p className="ls-muted">"—"</p>}
      {entries.map((entry, idx) => (
        <div key={idx} className="form-grid ls-mb-2">
          <label>
            {f.scopeId}
            <input
              value={entry.id}
              onChange={(e) => {
                const next = entries.slice();
                next[idx] = { ...entry, id: e.target.value };
                onChange(next);
              }}
              disabled={disabled}
            />
          </label>
          <label>
            {f.modelId}
            <input
              value={entry.model}
              onChange={(e) => {
                const next = entries.slice();
                next[idx] = { ...entry, model: e.target.value };
                onChange(next);
              }}
              disabled={disabled}
            />
          </label>
          {!disabled && (
            <div className="ls-form-actions">
              <button
                type="button"
                className="ls-button ls-button--secondary"
                onClick={() => onChange(entries.filter((_, i) => i !== idx))}
              >
                {f.removeOverride}
              </button>
            </div>
          )}
        </div>
      ))}
      {!disabled && (
        <button
          type="button"
          className="ls-button ls-button--secondary"
          onClick={() => onChange([...entries, { id: "", model: "" }])}
        >
          {f.addOverride}
        </button>
      )}
    </fieldset>
  );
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
  const key = row.key as KeyName;
  const [draft, setDraft] = useState<Record<string, any>>(row.value || {});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setDraft(row.value || {});
    setError(null);
    setNotice(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [row.key]);

  function setField(name: string, value: any) {
    setDraft((d) => ({ ...d, [name]: value }));
  }

  function reset() {
    setDraft(row.value || {});
    setError(null);
    setNotice(null);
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
        setError(copy.unknownFieldError);
        setSaving(false);
        return;
      }
      value.workdays = parsed;
    }
    if (key === "forecast.model_selection") {
      for (const mapField of ["sites", "teams"] as const) {
        if (Array.isArray(value[mapField])) {
          value[mapField] = fromMapEntries(value[mapField] as MapEntry[]);
        } else if (typeof value[mapField] === "string") {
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
    const intFields = ["horizon_weeks", "publish_lead_days", "solver_time_cap_seconds", "retention_days", "interval_minutes", "audit_retention_days"];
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
    for (const f of ["seventh_day", "enabled", "enabled_by_default", "include_headers", "legal_hold", "export_include_metadata"]) {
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
  const v = strings.settingsPage.values;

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
      {key === "demand.defaults" && (
        <div className="form-grid">
          <label>
            {f.interval_minutes}
            <select value={Number(draft.interval_minutes ?? 60)} onChange={(e) => setField("interval_minutes", Number(e.target.value))} disabled={disabled}>
              <option value={30}>{v.minutes30}</option>
              <option value={60}>{v.minutes60}</option>
            </select>
          </label>
          <label>
            {f.auto_generate_mode}
            <select value={draft.auto_generate_mode ?? "even_split"} onChange={(e) => setField("auto_generate_mode", e.target.value)} disabled={disabled}>
              <option value="even_split">{v.even_split}</option>
              <option value="profile">{v.profile}</option>
            </select>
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
              <option value="dow_trend">{v.dow_trend}</option>
              <option value="dow_median">{v.dow_median}</option>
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
          <MapEditor
            label={f.site_model_overrides}
            entries={Array.isArray(draft.sites) ? (draft.sites as MapEntry[]) : toMapEntries(draft.sites)}
            onChange={(next) => setField("sites", next)}
            disabled={disabled}
          />
          <MapEditor
            label={f.team_model_overrides}
            entries={Array.isArray(draft.teams) ? (draft.teams as MapEntry[]) : toMapEntries(draft.teams)}
            onChange={(next) => setField("teams", next)}
            disabled={disabled}
          />
        </div>
      )}
      {key === "automation.defaults" && (
        <div className="form-grid">
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.enabled_by_default)}
              onChange={(e) => setField("enabled_by_default", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.enabled_by_default}</span>
          </label>
          <label>
            {f.misfire_policy}
            <select value={draft.misfire_policy ?? "skip"} onChange={(e) => setField("misfire_policy", e.target.value)} disabled={disabled}>
              <option value="skip">{v.skip}</option>
              <option value="run_once">{v.run_once}</option>
            </select>
          </label>
          <label>
            {f.default_timezone}
            <input
              value={draft.default_timezone ?? ""}
              onChange={(e) => setField("default_timezone", e.target.value)}
              disabled={disabled}
              placeholder="UTC"
            />
          </label>
        </div>
      )}
      {key === "reports.defaults" && (
        <div className="form-grid">
          <label>
            {f.default_format}
            <select value={draft.default_format ?? "csv"} onChange={(e) => setField("default_format", e.target.value)} disabled={disabled}>
              <option value="csv">{v.csv}</option>
              <option value="xlsx">{v.xlsx}</option>
            </select>
          </label>
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.include_headers ?? true)}
              onChange={(e) => setField("include_headers", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.include_headers}</span>
          </label>
          <label>
            {f.default_timezone}
            <input
              value={draft.default_timezone ?? ""}
              onChange={(e) => setField("default_timezone", e.target.value)}
              disabled={disabled}
              placeholder="UTC"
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
              <option value="contracted">{v.contracted}</option>
              <option value="fixed">{v.fixed}</option>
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
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.seventh_day)}
              onChange={(e) => setField("seventh_day", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.seventh_day}</span>
          </label>
        </div>
      )}
      {key === "update_check" && (
        <div className="form-grid">
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.enabled)}
              onChange={(e) => setField("enabled", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.enabled}</span>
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
      {key === "compliance" && (
        <div className="form-grid">
          <label>
            {f.audit_retention_days}
            <input type="number" min={30} max={3650} value={draft.audit_retention_days ?? ""} onChange={(e) => setField("audit_retention_days", e.target.value)} disabled={disabled} />
          </label>
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.legal_hold)}
              onChange={(e) => setField("legal_hold", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.legal_hold}</span>
          </label>
          <label className="ls-checkbox">
            <input
              type="checkbox"
              checked={Boolean(draft.export_include_metadata ?? true)}
              onChange={(e) => setField("export_include_metadata", e.target.checked)}
              disabled={disabled}
            />
            <span>{f.export_include_metadata}</span>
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
          <button className="ls-button ls-button--secondary" type="button" onClick={reset} disabled={saving}>
            {copy.reset}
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

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.settingsPage.title} description={strings.settingsPage.intro} />
      {!isAdmin && <p className="ls-muted" role="status">{pageCopy.readOnly}</p>}

      {loading && <LoadingState label={pageCopy.loading} />}
      {error && <ErrorState message={error} />}
      {forbidden && <ErrorState message={strings.errors.forbiddenTitle} />}

      {!loading && !forbidden && GROUPS.map((group) => {
        const groupRows = group.keys.map((k) => byKey.get(k)).filter((r): r is SettingRow => Boolean(r));
        if (groupRows.length === 0) return null;
        return (
          <section key={group.id} className="ls-page-stack" aria-label={group.label}>
            <h2 className="ls-section-title">{group.label}</h2>
            {groupRows.map((row) => (
              <div key={row.key} id={`settings-${row.key.replace(/\./g, "-")}`}>
                <SectionCard row={row} isAdmin={isAdmin} onSaved={onSaved} />
              </div>
            ))}
          </section>
        );
      })}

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
