// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from "react";

import { asRoleCode } from "../api";
import { apiClient } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { ImportLink } from "../components/ImportLink";
import { strings } from "../i18n/strings";

type TimeOffType = { id: number; name: string };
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

function fmt(r: TimeOffRequest): string {
  const base = r.start_date === r.end_date ? r.start_date : `${r.start_date} → ${r.end_date}`;
  if (r.partial_day === "am") return `${base} (AM)`;
  if (r.partial_day === "pm") return `${base} (PM)`;
  return base;
}

export function TimeOffReviewPage() {
  const t = strings.timeOff;
  const { user } = useAuth();
  const isAdmin = user ? asRoleCode(user.role_code) === "admin" : false;

  const [types, setTypes] = useState<TimeOffType[]>([]);
  const [items, setItems] = useState<TimeOffRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [statusFilter, setStatusFilter] = useState("submitted");
  const [notes, setNotes] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [typesRes, listRes] = await Promise.all([
        apiClient.GET("/api/v1/time-off-types" as any, { params: { query: { include_archived: true } } as any }),
        apiClient.GET("/api/v1/time-off-requests" as any, {
          params: { query: statusFilter ? { status: statusFilter } : {} } as any,
        }),
      ]);
      if (!typesRes.error) setTypes((((typesRes.data as any) ?? []) as TimeOffType[]));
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
  }, [statusFilter, t.loadFailed]);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(id: number, action: "approve" | "decline" | "cancel") {
    setBusyId(id);
    setError(null);
    setNotice(null);
    const path =
      action === "approve"
        ? "/api/v1/time-off-requests/{request_id_value}/approve"
        : action === "decline"
          ? "/api/v1/time-off-requests/{request_id_value}/decline"
          : "/api/v1/time-off-requests/{request_id_value}/cancel";
    try {
      const res = await apiClient.POST(path as any, {
        params: { path: { request_id_value: id } } as any,
        body: { decision_note: notes[id] || null } as any,
      });
      if (res.error) {
        setError((res.error as any)?.detail || t.decisionFailed);
      } else {
        setNotice(action === "approve" ? t.approvedMsg : action === "decline" ? t.declinedMsg : t.cancelled);
        await load();
      }
    } catch {
      setError(t.decisionFailed);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="ls-page-stack">
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{t.reviewTitle}</h2>
        </div>
        <ImportLink type="time_off" />
      </header>

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}

      <div className="ls-card">
        <label className="ls-field ls-field--narrow">
          <span className="ls-field__label">{t.statusLabel}</span>
          <select className="ls-input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">{t.filterAll}</option>
            <option value="submitted">{t.filterSubmitted}</option>
            <option value="approved">{t.filterApproved}</option>
            <option value="declined">{t.filterDeclined}</option>
            <option value="cancelled">{t.filterCancelled}</option>
          </select>
        </label>
      </div>

      <div className="ls-card">
        {loading ? <p>{strings.common.loading}</p> : null}
        {!loading && items.length === 0 ? <p>{t.emptyQueue}</p> : null}
        {!loading && items.length > 0 ? (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{t.employeeLabel}</th>
                  <th>{t.datesLabel}</th>
                  <th>{t.typeLabel}</th>
                  <th>{t.statusLabel}</th>
                  <th>{t.reasonLabel}</th>
                  <th>{t.decisionNoteLabel}</th>
                  <th>{t.actionsLabel}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id}>
                    <td>#{r.employee_id}</td>
                    <td>{fmt(r)}</td>
                    <td>{types.find((x) => x.id === r.type_id)?.name ?? r.type_id}</td>
                    <td><span className={`ls-badge ls-badge--${r.status}`}>{statusLabel(r.status)}</span></td>
                    <td>{r.reason || "—"}</td>
                    <td>
                      {r.status === "submitted" || (isAdmin && r.status === "approved") ? (
                        <input
                          className="ls-input"
                          aria-label={`${t.decisionNoteLabel} ${r.id}`}
                          value={notes[r.id] ?? ""}
                          onChange={(e) => setNotes((prev) => ({ ...prev, [r.id]: e.target.value }))}
                        />
                      ) : (
                        r.decision_note || "—"
                      )}
                    </td>
                    <td>
                      {r.status === "submitted" ? (
                        <div className="ls-row-actions">
                          <button className="ls-button ls-button--primary" type="button" disabled={busyId === r.id} onClick={() => void act(r.id, "approve")}>
                            {t.approve}
                          </button>
                          <button className="ls-button ls-button--secondary" type="button" disabled={busyId === r.id} onClick={() => void act(r.id, "decline")}>
                            {t.decline}
                          </button>
                        </div>
                      ) : null}
                      {isAdmin && r.status === "approved" ? (
                        <button className="ls-button ls-button--secondary" type="button" disabled={busyId === r.id} onClick={() => void act(r.id, "cancel")}>
                          {t.cancel}
                        </button>
                      ) : null}
                      {!(r.status === "submitted" || (isAdmin && r.status === "approved")) ? "—" : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </div>
  );
}
