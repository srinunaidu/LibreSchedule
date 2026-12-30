// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from "react";

import { apiClient } from "../api/client";
import { strings } from "../i18n/strings";

type TimeOffType = {
  id: number;
  code: string;
  name: string;
  counts_as_absence: boolean;
  archived_at: string | null;
};

type TimeOffRequest = {
  id: number;
  employee_id: number;
  type_id: number;
  start_date: string;
  end_date: string;
  partial_day: string;
  reason: string | null;
  status: string;
  submitted_at: string;
  decided_by: number | null;
  decided_at: string | null;
  decision_note: string | null;
};

function statusLabel(status: string): string {
  const t = strings.timeOff;
  switch (status) {
    case "submitted":
      return t.statusSubmitted;
    case "approved":
      return t.statusApproved;
    case "declined":
      return t.statusDeclined;
    case "cancelled":
      return t.statusCancelled;
    default:
      return status;
  }
}

function formatDates(r: TimeOffRequest): string {
  const base = r.start_date === r.end_date ? r.start_date : `${r.start_date} → ${r.end_date}`;
  if (r.partial_day === "am") return `${base} (AM)`;
  if (r.partial_day === "pm") return `${base} (PM)`;
  return base;
}

export function MyTimeOffPage() {
  const t = strings.timeOff;
  const [types, setTypes] = useState<TimeOffType[]>([]);
  const [items, setItems] = useState<TimeOffRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  const [typeId, setTypeId] = useState<string>("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [partialDay, setPartialDay] = useState("full");
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [typesRes, listRes] = await Promise.all([
        apiClient.GET("/api/v1/time-off-types" as any, {}),
        apiClient.GET("/api/v1/me/time-off" as any, {}),
      ]);
      if (typesRes.error) {
        setError((typesRes.error as any)?.detail || t.loadTypesFailed);
        setTypes([]);
      } else {
        const rows = ((typesRes.data as any) ?? []) as TimeOffType[];
        setTypes(rows);
        if (rows.length > 0 && !typeId) setTypeId(String(rows[0].id));
      }
      if (listRes.error) {
        const status = (listRes.response as any)?.status;
        if (status === 403) setError(strings.errors.forbiddenBody);
        else setError((listRes.error as any)?.detail || t.loadFailed);
        setItems([]);
      } else {
        setItems((((listRes.data as any)?.items) ?? []) as TimeOffRequest[]);
      }
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed, t.loadTypesFailed, typeId]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    setError(null);
    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/me/time-off" as any, {
        body: {
          type_id: Number(typeId),
          start_date: startDate,
          end_date: endDate,
          partial_day: partialDay,
          reason: reason || null,
        } as any,
      });
      if (res.error) {
        setError((res.error as any)?.detail || t.submitFailed);
      } else {
        setNotice(t.submitted);
        setReason("");
        await load();
      }
    } catch {
      setError(t.submitFailed);
    } finally {
      setSubmitting(false);
    }
  }

  async function onCancel(id: number) {
    setNotice(null);
    setError(null);
    setBusyId(id);
    try {
      const res = await apiClient.POST("/api/v1/me/time-off/{request_id_value}/cancel" as any, {
        params: { path: { request_id_value: id } } as any,
        body: {} as any,
      });
      if (res.error) {
        setError((res.error as any)?.detail || t.cancelFailed);
      } else {
        setNotice(t.cancelled);
        await load();
      }
    } catch {
      setError(t.cancelFailed);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{t.title}</h2>
        </div>
      </header>

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}

      <section className="ls-card" aria-labelledby="timeoff-request-heading">
        <h3 id="timeoff-request-heading" className="ls-card__title">{t.requestHeading}</h3>
        <form className="ls-form" onSubmit={onSubmit}>
          <label className="ls-field">
            <span className="ls-field__label">{t.typeLabel}</span>
            <select className="ls-input" value={typeId} onChange={(e) => setTypeId(e.target.value)} required>
              {types.length === 0 ? <option value="">{t.noTypes}</option> : null}
              {types.map((tt) => (
                <option key={tt.id} value={tt.id}>{tt.name}</option>
              ))}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-field__label">{t.startDateLabel}</span>
            <input className="ls-input" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
          </label>
          <label className="ls-field">
            <span className="ls-field__label">{t.endDateLabel}</span>
            <input className="ls-input" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
          </label>
          <label className="ls-field">
            <span className="ls-field__label">{t.partialDayLabel}</span>
            <select className="ls-input" value={partialDay} onChange={(e) => setPartialDay(e.target.value)}>
              <option value="full">{t.partialFull}</option>
              <option value="am">{t.partialAm}</option>
              <option value="pm">{t.partialPm}</option>
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-field__label">{t.reasonLabel}</span>
            <textarea className="ls-input" value={reason} onChange={(e) => setReason(e.target.value)} rows={3} />
          </label>
          <div className="ls-form__actions">
            <button className="ls-button ls-button--primary" type="submit" disabled={submitting || types.length === 0}>
              {submitting ? t.submitting : t.submit}
            </button>
          </div>
        </form>
      </section>

      <section className="ls-card" aria-labelledby="timeoff-history-heading" style={{ marginTop: 16 }}>
        <h3 id="timeoff-history-heading" className="ls-card__title">{t.historyHeading}</h3>
        {loading ? <p>{strings.common.loading}</p> : null}
        {!loading && items.length === 0 ? <p>{t.emptyMine}</p> : null}
        {!loading && items.length > 0 ? (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{t.datesLabel}</th>
                  <th>{t.typeLabel}</th>
                  <th>{t.statusLabel}</th>
                  <th>{t.reasonLabel}</th>
                  <th>{t.actionsLabel}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id}>
                    <td>{formatDates(r)}</td>
                    <td>{types.find((x) => x.id === r.type_id)?.name ?? r.type_id}</td>
                    <td><span className={`ls-badge ls-badge--${r.status}`}>{statusLabel(r.status)}</span></td>
                    <td>{r.reason || "—"}</td>
                    <td>
                      {r.status === "submitted" ? (
                        <button
                          className="ls-button ls-button--secondary"
                          type="button"
                          disabled={busyId === r.id}
                          onClick={() => void onCancel(r.id)}
                        >
                          {busyId === r.id ? t.cancelling : t.cancel}
                        </button>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </div>
  );
}
