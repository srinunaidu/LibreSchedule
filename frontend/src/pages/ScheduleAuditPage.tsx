// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";

import {
  scheduleAuditApi,
  type ScheduleAuditEntry,
  type ScheduleAuditFilters,
} from "../api/scheduleAudit";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui";
import { strings, t } from "../i18n/strings";

const PAGE_SIZE = 50;
const KNOWN_ACTIONS = [
  "schedule.create",
  "schedule.publish",
  "schedule.archive",
  "schedule.new_version",
  "schedule.delete",
  "assignment.create",
  "assignment.update",
  "assignment.delete",
  "bulk.copy_day",
  "bulk.clear_day",
];

type FilterDraft = {
  schedule_id: string;
  site_id: string;
  week_start: string;
  action: string;
  actor_user_id: string;
  edit_date_from: string;
  edit_date_to: string;
};

function numberOrUndefined(value: string): number | undefined {
  const trimmed = value.trim();
  if (!trimmed) return undefined;
  const parsed = Number(trimmed);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined;
}

export function ScheduleAuditPage() {
  const s = strings.scheduleAuditPage;
  const [searchParams] = useSearchParams();
  const initialScheduleId = searchParams.get("schedule_id") ?? "";
  const [draft, setDraft] = useState<FilterDraft>({
    schedule_id: initialScheduleId,
    site_id: "",
    week_start: "",
    action: "",
    actor_user_id: "",
    edit_date_from: "",
    edit_date_to: "",
  });
  const [filters, setFilters] = useState<ScheduleAuditFilters>({
    page: 1,
    page_size: PAGE_SIZE,
    schedule_id: numberOrUndefined(initialScheduleId),
  });
  const [items, setItems] = useState<ScheduleAuditEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (next: ScheduleAuditFilters) => {
    setLoading(true);
    setError(null);
    const res = await scheduleAuditApi.list(next);
    if (res.ok) {
      setItems(res.data.items);
      setTotal(res.data.total);
      setPage(res.data.page);
    } else {
      setError(res.error.detail || s.loadError);
    }
    setLoading(false);
  }, [s.loadError]);

  useEffect(() => {
    void load(filters);
  }, [filters, load]);

  function setField(name: keyof FilterDraft, value: string) {
    setDraft((prev) => ({ ...prev, [name]: value }));
  }

  function onApply(event: FormEvent) {
    event.preventDefault();
    setFilters({
      page: 1,
      page_size: PAGE_SIZE,
      schedule_id: numberOrUndefined(draft.schedule_id),
      site_id: numberOrUndefined(draft.site_id),
      week_start: draft.week_start || undefined,
      action: draft.action || undefined,
      actor_user_id: numberOrUndefined(draft.actor_user_id),
      edit_date_from: draft.edit_date_from || undefined,
      edit_date_to: draft.edit_date_to || undefined,
    });
  }

  function onClear() {
    setDraft({
      schedule_id: "",
      site_id: "",
      week_start: "",
      action: "",
      actor_user_id: "",
      edit_date_from: "",
      edit_date_to: "",
    });
    setFilters({ page: 1, page_size: PAGE_SIZE });
  }

  function goPage(nextPage: number) {
    setFilters((prev) => ({ ...prev, page: nextPage }));
  }

  const from = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = Math.min(total, (page - 1) * PAGE_SIZE + items.length);

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={s.title}
        description={s.intro}
        actions={
          <a className="ls-button ls-button--secondary" href={scheduleAuditApi.exportUrl(filters)}>
            {s.export}
          </a>
        }
      />

      {error ? <Alert kind="error">{error}</Alert> : null}

      <form className="ls-panel" onSubmit={onApply} aria-label={s.filters}>
        <div className="ls-form-grid">
          <label className="ls-field">
            <span className="ls-label">{s.scheduleId}</span>
            <input
              className="ls-input"
              aria-label={s.scheduleId}
              inputMode="numeric"
              value={draft.schedule_id}
              onChange={(event) => setField("schedule_id", event.target.value)}
            />
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.siteId}</span>
            <input
              className="ls-input"
              aria-label={s.siteId}
              inputMode="numeric"
              value={draft.site_id}
              onChange={(event) => setField("site_id", event.target.value)}
            />
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.weekStart}</span>
            <input
              className="ls-input"
              aria-label={s.weekStart}
              type="date"
              value={draft.week_start}
              onChange={(event) => setField("week_start", event.target.value)}
            />
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.action}</span>
            <select
              className="ls-select"
              aria-label={s.action}
              value={draft.action}
              onChange={(event) => setField("action", event.target.value)}
            >
              <option value="">{s.allActions}</option>
              {KNOWN_ACTIONS.map((action) => (
                <option key={action} value={action}>
                  {action}
                </option>
              ))}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.actorUserId}</span>
            <input
              className="ls-input"
              aria-label={s.actorUserId}
              inputMode="numeric"
              value={draft.actor_user_id}
              onChange={(event) => setField("actor_user_id", event.target.value)}
            />
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.editFrom}</span>
            <input
              className="ls-input"
              aria-label={s.editFrom}
              type="date"
              value={draft.edit_date_from}
              onChange={(event) => setField("edit_date_from", event.target.value)}
            />
          </label>
          <label className="ls-field">
            <span className="ls-label">{s.editTo}</span>
            <input
              className="ls-input"
              aria-label={s.editTo}
              type="date"
              value={draft.edit_date_to}
              onChange={(event) => setField("edit_date_to", event.target.value)}
            />
          </label>
        </div>
        <div className="ls-flex-row" style={{ gap: 8, marginTop: 10 }}>
          <Button type="submit">{s.apply}</Button>
          <Button type="button" variant="secondary" onClick={onClear}>
            {s.clear}
          </Button>
        </div>
      </form>

      {loading ? (
        <LoadingState label={s.loading} />
      ) : items.length === 0 ? (
        <EmptyState message={s.empty} />
      ) : (
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{s.at}</th>
                <th>{s.schedule}</th>
                <th>{s.siteId}</th>
                <th>{s.weekStart}</th>
                <th>{s.assignment}</th>
                <th>{s.editDate}</th>
                <th>{s.actionCol}</th>
                <th>{s.actor}</th>
                <th>{s.reason}</th>
                <th>{s.requestId}</th>
                <th>{s.details}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((entry) => (
                <tr key={entry.id}>
                  <td>{entry.created_at}</td>
                  <td>{entry.schedule_id ?? s.none}</td>
                  <td>{entry.site_id ?? s.none}</td>
                  <td>{entry.week_start ?? s.none}</td>
                  <td>{entry.assignment_id ?? s.none}</td>
                  <td>{entry.edit_date ?? s.none}</td>
                  <td>{entry.action}</td>
                  <td>
                    {entry.actor_user_id != null
                      ? `${entry.actor_user_id} (${entry.actor_email ?? entry.actor_role ?? s.none})`
                      : entry.actor_role ?? s.none}
                  </td>
                  <td>{entry.reason ?? s.none}</td>
                  <td>{entry.request_id ?? s.none}</td>
                  <td>
                    <details>
                      <summary>{s.details}</summary>
                      <div>
                        <strong>{s.before}:</strong>
                        <pre>{entry.before ? JSON.stringify(entry.before, null, 2) : s.none}</pre>
                      </div>
                      <div>
                        <strong>{s.after}:</strong>
                        <pre>{entry.after ? JSON.stringify(entry.after, null, 2) : s.none}</pre>
                      </div>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="ls-pagination">
        <button
          className="ls-button ls-button--secondary ls-button--sm"
          type="button"
          disabled={page <= 1}
          onClick={() => goPage(page - 1)}
        >
          {s.previous}
        </button>
        <span className="ls-pagination__info">
          {t(s.pageInfo, { from, to, total })}
        </span>
        <button
          className="ls-button ls-button--secondary ls-button--sm"
          type="button"
          disabled={page * PAGE_SIZE >= total}
          onClick={() => goPage(page + 1)}
        >
          {s.next}
        </button>
      </div>
    </div>
  );
}
