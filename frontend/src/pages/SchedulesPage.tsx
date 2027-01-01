// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";

import { schedulesApi, type Schedule } from "../api/schedules";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button } from "../components/ui";
import { strings } from "../i18n/strings";

export function SchedulesPage() {
  const [items, setItems] = useState<Schedule[]>([]);
  const [siteId, setSiteId] = useState("");
  const [weekStart, setWeekStart] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await schedulesApi.list({
      site_id: siteId || undefined,
      week_start: weekStart || undefined,
      status: status || undefined,
    });
    setLoading(false);
    if (res.ok) setItems(res.data.items);
    else setError(res.error.detail ?? strings.schedules.loadError);
  }, [siteId, weekStart, status]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function createDraft(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await schedulesApi.create({ site_id: Number(siteId), week_start: weekStart });
    if (res.ok) {
      setWeekStart("");
      await load();
    } else {
      setError(res.error.detail ?? strings.schedules.createError);
    }
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.schedules.title} description={strings.schedules.subtitle} />

      {error ? <Alert kind="error">{error}</Alert> : null}

      <section className="ls-panel">
        <h3 className="ls-panel__title">{strings.schedules.create}</h3>
        <form onSubmit={createDraft} className="ls-form ls-form-row">
          <div className="ls-field">
            <label className="ls-label" htmlFor="schedule-site-id">
              {strings.schedules.siteId}
            </label>
            <input
              id="schedule-site-id"
              className="ls-input"
              inputMode="numeric"
              value={siteId}
              onChange={(e) => setSiteId(e.target.value)}
              required
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="schedule-week-start">
              {strings.schedules.weekStart}
            </label>
            <input
              id="schedule-week-start"
              className="ls-input"
              type="date"
              value={weekStart}
              onChange={(e) => setWeekStart(e.target.value)}
              required
            />
          </div>
          <Button type="submit">{strings.schedules.createAction}</Button>
          <Button
            variant="secondary"
            onClick={() => void load()}
            disabled={loading}
          >
            {strings.schedules.refresh}
          </Button>
        </form>
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.schedules.title}</h3>
          <div className="ls-panel__actions">
            <label className="ls-field ls-field--narrow">
              <span className="ls-visually-hidden">{strings.schedules.status}</span>
              <select
                className="ls-select"
                aria-label={strings.schedules.status}
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">{strings.schedules.allStatuses}</option>
                <option value="draft">{strings.schedules.statusDraft}</option>
                <option value="published">{strings.schedules.statusPublished}</option>
                <option value="archived">{strings.schedules.statusArchived}</option>
              </select>
            </label>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void load()}
              disabled={loading}
            >
              {strings.common.apply}
            </Button>
          </div>
        </div>

        {loading ? (
          <LoadingState label={strings.schedules.loading} />
        ) : items.length === 0 ? (
          <EmptyState message={strings.schedules.empty} />
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{strings.schedules.colId}</th>
                  <th>{strings.schedules.colSite}</th>
                  <th>{strings.schedules.colWeekStart}</th>
                  <th>{strings.schedules.version}</th>
                  <th>{strings.schedules.status}</th>
                  <th>{strings.common.actions}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((s) => (
                  <tr key={s.id}>
                    <td>{s.id}</td>
                    <td>{s.site_id}</td>
                    <td>{s.week_start}</td>
                    <td>{s.version}</td>
                    <td>
                      <Badge
                        tone={
                          s.status === "published"
                            ? "success"
                            : s.status === "archived"
                              ? "neutral"
                              : "warning"
                        }
                      >
                        {s.status}
                      </Badge>
                    </td>
                    <td>
                      <Link
                        className="ls-button ls-button--ghost ls-button--sm"
                        to={`/schedules/${s.id}`}
                      >
                        {strings.schedules.open}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
