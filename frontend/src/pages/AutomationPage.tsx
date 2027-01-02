// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import { jobSchedulesApi, type JobSchedule, type JobScheduleCreate } from "../api/jobSchedules";
import { useAuth } from "../auth/AuthProvider";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router";
import { Button } from "../components/ui";
import { strings } from "../i18n/strings";

const KINDS = [
  "forecast.run",
  "demand.generate",
  "reports.export",
  "schedule_audit.export",
  "notifications.digest",
  "schedule.auto_publish",
  "schedule.stale_draft_cleanup",
  "schedule.shift_reminders",
  "alerts.evaluate",
] as const;

const RECIPE_PRESETS: Record<string, { payload: string; cron: string; interval: string }> = {
  "schedule.auto_publish": {
    payload: '{"horizon_weeks": 2}',
    cron: "0 18 * * 5",
    interval: "10080",
  },
  "schedule.stale_draft_cleanup": {
    payload: '{"older_than_days": 14}',
    cron: "0 3 * * 0",
    interval: "10080",
  },
  "schedule.shift_reminders": {
    payload: '{"days_ahead": 3}',
    cron: "0 8 * * *",
    interval: "1440",
  },
};
const S = strings.automation;

type FormState = {
  name: string;
  kind: string;
  schedule_type: "cron" | "interval";
  cron_expr: string;
  interval_minutes: string;
  timezone: string;
  misfire_policy: "skip" | "run_once";
  enabled: boolean;
  payloadText: string;
};

const emptyForm = (): FormState => ({
  name: "",
  kind: "forecast.run",
  schedule_type: "interval",
  cron_expr: "0 2 * * *",
  interval_minutes: "1440",
  timezone: S.tzDefault,
  misfire_policy: "skip",
  enabled: true,
  payloadText: "{}",
});

export function AutomationPage() {
  const { user } = useAuth();
  const isAdmin = user?.role_code === "admin";
  const [items, setItems] = useState<JobSchedule[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(emptyForm());
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await jobSchedulesApi.list(100, 0);
    if (res.ok) setItems(res.data.items || []);
    else setError(res.error.detail || S.loadError);
    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function applyKind(kind: string) {
    const preset = RECIPE_PRESETS[kind];
    setForm((f) => ({
      ...f,
      kind,
      payloadText: preset ? preset.payload : "{}",
      cron_expr: preset ? preset.cron : f.cron_expr,
      interval_minutes: preset ? preset.interval : f.interval_minutes,
    }));
  }

  function applyRecipe(kind: string, name: string) {
    const preset = RECIPE_PRESETS[kind];
    if (!preset) return;
    setForm((f) => ({
      ...f,
      name,
      kind,
      schedule_type: "cron",
      cron_expr: preset.cron,
      interval_minutes: preset.interval,
      payloadText: preset.payload,
    }));
  }

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    let payload: Record<string, unknown> = {};
    try {
      payload = JSON.parse(form.payloadText || "{}") as Record<string, unknown>;
    } catch {
      setError(S.createError);
      setSaving(false);
      return;
    }
    const body: JobScheduleCreate = {
      name: form.name.trim(),
      kind: form.kind,
      schedule_type: form.schedule_type,
      cron_expr: form.schedule_type === "cron" ? form.cron_expr.trim() : null,
      interval_minutes: form.schedule_type === "interval" ? Number(form.interval_minutes) : null,
      timezone: form.timezone.trim() || S.tzDefault,
      payload,
      misfire_policy: form.misfire_policy,
      enabled: form.enabled,
    };
    const res = await jobSchedulesApi.create(body);
    if (res.ok) {
      setNotice(S.created);
      setForm(emptyForm());
      await load();
    } else {
      setError(res.error.detail || S.createError);
    }
    setSaving(false);
  }

  async function onToggle(s: JobSchedule) {
    setNotice(null);
    const res = await jobSchedulesApi.update(s.id, { enabled: !s.enabled });
    if (res.ok) { setNotice(s.enabled ? S.disabledMsg : S.enabledMsg); await load(); }
    else setError(res.error.detail || S.updateError);
  }

  async function onRunNow(s: JobSchedule) {
    setNotice(null);
    const res = await jobSchedulesApi.runNow(s.id);
    if (res.ok) { setNotice(`${S.runNow}: #${res.data.id}`); await load(); }
    else setError(res.error.detail || S.runError);
  }

  async function onDelete(s: JobSchedule) {
    if (!window.confirm(`${S.delete}?`)) return;
    setNotice(null);
    const res = await jobSchedulesApi.remove(s.id);
    if (res.ok) { setNotice(S.deleted); await load(); }
    else setError(res.error.detail || S.deleteError);
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={S.title} description={S.subtitle} actions={<Link className="ls-button ls-button--secondary" to="/settings#settings-automation-defaults">{strings.settingsPage.configure}</Link>} />

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}

      {isAdmin ? (
        <section className="ls-panel">
          <h3 className="ls-panel__title">{S.create}</h3>
          <p className="ls-muted ls-mb-2">{S.recipeHint}</p>
          <div className="ls-flex-row ls-mb-3">
            <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => applyRecipe("schedule.auto_publish", S.recipeAutoPublish)}>
              {S.recipeAutoPublish}
            </button>
            <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => applyRecipe("schedule.stale_draft_cleanup", S.recipeStaleCleanup)}>
              {S.recipeStaleCleanup}
            </button>
            <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => applyRecipe("schedule.shift_reminders", S.recipeShiftReminders)}>
              {S.recipeShiftReminders}
            </button>
          </div>
          <form onSubmit={(e) => void onCreate(e)} className="ls-form-grid">
            <label className="ls-field">{S.name}
              <input className="ls-input" value={form.name} onChange={(e) => update("name", e.target.value)} required maxLength={200} />
            </label>
            <label className="ls-field">{S.kind}
              <select className="ls-input" value={form.kind} onChange={(e) => applyKind(e.target.value)}>
                {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </label>
            <label className="ls-field">{S.scheduleType}
              <select className="ls-input" value={form.schedule_type} onChange={(e) => update("schedule_type", e.target.value as "cron" | "interval")}>
                <option value="interval">{S.interval}</option>
                <option value="cron">{S.cron}</option>
              </select>
            </label>
            {form.schedule_type === "cron" ? (
              <label className="ls-field">{S.cronExpr}
                <input className="ls-input" value={form.cron_expr} onChange={(e) => update("cron_expr", e.target.value)} placeholder="0 2 * * *" />
              </label>
            ) : (
              <label className="ls-field">{S.intervalMinutes}
                <input className="ls-input" type="number" min={1} value={form.interval_minutes} onChange={(e) => update("interval_minutes", e.target.value)} />
              </label>
            )}
            <label className="ls-field">{S.timezone}
              <input className="ls-input" value={form.timezone} onChange={(e) => update("timezone", e.target.value)} placeholder={S.tzDefault} />
            </label>
            <label className="ls-field">{S.misfire}
              <select className="ls-input" value={form.misfire_policy} onChange={(e) => update("misfire_policy", e.target.value as "skip" | "run_once")}>
                <option value="skip">{S.skip}</option>
                <option value="run_once">{S.runOnce}</option>
              </select>
            </label>
            <label className="ls-field" style={{ gridColumn: "1 / -1" }}>{S.payload}
              <textarea className="ls-input" rows={3} value={form.payloadText} onChange={(e) => update("payloadText", e.target.value)} />
            </label>
            <label className="ls-field ls-field--inline">
              <input type="checkbox" checked={form.enabled} onChange={(e) => update("enabled", e.target.checked)} /> {S.enabled}
            </label>
            <div>
              <Button type="submit" disabled={saving}>{saving ? S.saving : S.save}</Button>
            </div>
          </form>
        </section>
      ) : null}

      {loading ? <LoadingState label={S.loading} /> : items.length === 0 ? <EmptyState message={S.empty} /> : (
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{S.colName}</th>
                <th>{S.colKind}</th>
                <th>{S.colSchedule}</th>
                <th>{S.colTz}</th>
                <th>{S.colEnabled}</th>
                <th>{S.colNextRun}</th>
                <th>{S.colLastRun}</th>
                <th>{S.colLastStatus}</th>
                <th>{S.colLastJob}</th>
                {isAdmin ? <th>{S.colActions}</th> : null}
              </tr>
            </thead>
            <tbody>
              {items.map((s) => (
                <tr key={s.id}>
                  <td>{s.name}</td>
                  <td><code>{s.kind}</code></td>
                  <td>{s.schedule_type === "cron" ? s.cron_expr : `${s.interval_minutes}m`}</td>
                  <td>{s.timezone}</td>
                  <td>{s.enabled ? S.yes : S.no}</td>
                  <td>{s.next_run_at || "-"}</td>
                  <td>{s.last_run_at || "-"}</td>
                  <td>{s.last_status || "-"}{s.last_error ? <div className="ls-muted">{s.last_error}</div> : null}</td>
                  <td>{s.last_job_id ?? "-"}</td>
                  {isAdmin ? (
                    <td className="ls-flex-row">
                      <Button variant="secondary" onClick={() => void onRunNow(s)}>{S.runNow}</Button>
                      <Button variant="secondary" onClick={() => void onToggle(s)}>{s.enabled ? S.disable : S.enable}</Button>
                      <Button variant="secondary" onClick={() => void onDelete(s)}>{S.delete}</Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
