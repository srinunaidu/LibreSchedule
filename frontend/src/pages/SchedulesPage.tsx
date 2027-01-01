// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { schedulesApi, type Schedule } from "../api/schedules";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function SchedulesPage() {
  const [items, setItems] = useState<Schedule[]>([]);
  const [siteId, setSiteId] = useState("");
  const [weekStart, setWeekStart] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load() {
    setLoading(true);
    setError(null);
    const res = await schedulesApi.list({
      site_id: siteId || undefined,
      week_start: weekStart || undefined,
      status: status || undefined,
    });
    setLoading(false);
    if (res.ok) setItems(res.data.items);
    else setError(res.error.detail ?? "Failed to load schedules");
  }

  useEffect(() => { void load(); }, []);

  async function createDraft(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await schedulesApi.create({ site_id: Number(siteId), week_start: weekStart });
    if (res.ok) {
      setWeekStart("");
      await load();
    } else {
      setError(res.error.detail ?? "Failed to create schedule");
    }
  }

  return (
    <div>
      <PageHeader title={strings.schedules.title} description={strings.schedules.subtitle} />
      {error && <div className="ls-alert ls-alert--error" role="alert">{error}</div>}

      <section className="ls-panel ls-mb-6">
        <h3 className="ls-panel__title">{strings.schedules.create}</h3>
        <form onSubmit={createDraft} className="ls-form-row" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          <label>Site ID <input className="ls-input" value={siteId} onChange={(e) => setSiteId(e.target.value)} required /></label>
          <label>{strings.schedules.weekStart} <input className="ls-input" type="date" value={weekStart} onChange={(e) => setWeekStart(e.target.value)} required /></label>
          <button className="ls-button ls-button--primary" type="submit">Create</button>
          <button className="ls-button" type="button" onClick={() => void load()} disabled={loading}>{loading ? "Loading..." : "Refresh"}</button>
        </form>
      </section>

      <section className="ls-panel">
        <div style={{ display: "flex", gap: 8, marginBottom: 12, flexWrap: "wrap" }}>
          <label>{strings.schedules.status}
            <select className="ls-input" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">{strings.schedules.allStatuses}</option>
              <option value="draft">{strings.schedules.statusDraft}</option>
              <option value="published">{strings.schedules.statusPublished}</option>
              <option value="archived">{strings.schedules.statusArchived}</option>
            </select>
          </label>
        </div>
        {items.length === 0 ? <p className="ls-empty__message">{strings.schedules.empty}</p> : (
          <table className="ls-table">
            <thead><tr><th>ID</th><th>Site</th><th>Week start</th><th>Version</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {items.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td>{s.site_id}</td><td>{s.week_start}</td><td>{s.version}</td><td>{s.status}</td>
                  <td><Link className="ls-link" to={`/schedules/${s.id}`}>{strings.schedules.open}</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
