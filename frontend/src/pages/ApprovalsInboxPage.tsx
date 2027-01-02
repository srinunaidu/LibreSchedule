// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from "react";

import { apiClient } from "../api/client";
import { strings, t } from "../i18n/strings";

type InboxItem = {
  item_type: "time_off" | "swap" | "giveaway" | "open_shift_claim" | "availability_change";
  id: number;
  status: string;
  site_id: number | null;
  team_id: number | null;
  employee_id: number | null;
  requester_name: string | null;
  submitted_at: string | null;
  date_start: string | null;
  date_end: string | null;
  summary: string;
  refs: Record<string, unknown>;
};

const TYPE_LABELS: Record<string, string> = {
  time_off: "Time-off",
  swap: "Swap",
  giveaway: "Giveaway",
  open_shift_claim: "Open-shift claim",
  availability_change: "Availability change",
};

export function ApprovalsInboxPage() {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("pending");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<Record<string, boolean>>({});

  const keyOf = (it: InboxItem) => `${it.item_type}:${it.id}`;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const query: any = { limit: 100, offset: 0 };
      if (typeFilter) query.type = typeFilter;
      if (statusFilter) query.status = statusFilter;
      const res = await apiClient.GET("/api/v1/approvals/inbox" as any, { params: { query } as any });
      if (res.error) {
        const status = (res.response as any)?.status;
        if (status === 403) setError(strings.errors.forbiddenBody);
        else setError((res.error as any)?.detail || strings.approvals.loadFailed);
        setItems([]);
      } else {
        setItems((((res.data as any)?.items) ?? []) as InboxItem[]);
      }
    } catch {
      setError(strings.approvals.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [typeFilter, statusFilter]);

  useEffect(() => { void load(); }, [load]);

  async function decide(it: InboxItem, action: "approve" | "decline") {
    const k = keyOf(it);
    const note = (notes[k] ?? "").trim() || undefined;
    if (action === "decline" && !note) {
      setError(strings.approvals.reasonRequired);
      return;
    }
    setBusyKey(k);
    setError(null);
    setNotice(null);
    // optimistic: remove from list
    const prev = items;
    setItems((cur) => cur.filter((x) => keyOf(x) !== k));
    try {
      const path = action === "approve"
        ? "/api/v1/approvals/inbox/{item_type}/{item_id}/approve"
        : "/api/v1/approvals/inbox/{item_type}/{item_id}/decline";
      const res = await apiClient.POST(path as any, {
        params: { path: { item_type: it.item_type, item_id: it.id } } as any,
        body: { decision_note: note } as any,
      });
      if (res.error) {
        setItems(prev); // rollback
        setError((res.error as any)?.detail || strings.approvals.decisionFailed);
      } else {
        const actionLabel = action === "approve" ? "approved" : "declined";
        setNotice(t(strings.approvals.decisionSuccess, { type: TYPE_LABELS[it.item_type] ?? it.item_type, id: it.id, action: actionLabel }));
      }
    } catch {
      setItems(prev);
      setError(strings.approvals.decisionFailed);
    } finally {
      setBusyKey(null);
    }
  }

  async function bulkTimeOff(action: "approve" | "decline") {
    const ids = items.filter((i) => i.item_type === "time_off" && selected[keyOf(i)]).map((i) => i.id);
    if (ids.length === 0) { setError(strings.approvals.selectTimeOffBulk); return; }
    const note = (notes["__bulk__"] ?? "").trim() || undefined;
    if (action === "decline" && !note) { setError(strings.approvals.reasonRequired); return; }
    setBusyKey("__bulk__");
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.POST("/api/v1/approvals/inbox/time-off/bulk" as any, {
        body: { action, ids, decision_note: note } as any,
      });
      if (res.error) {
        setError((res.error as any)?.detail || strings.approvals.bulkFailed);
      } else {
        const data = res.data as any;
        setNotice(t(strings.approvals.bulkSuccess, { action, succeeded: data.succeeded, failed: data.failed }));
        void load();
      }
    } catch {
      setError(strings.approvals.bulkFailed);
    } finally {
      setBusyKey(null);
    }
  }

  const visibleTypes = ["", "time_off", "swap", "giveaway", "open_shift_claim", "availability_change"];

  return (
    <main className="p-6 space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">{strings.approvals.title}</h1>
        <p className="text-sm text-slate-600">{strings.approvals.subtitle}</p>
      </div>

      {error && <div role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">{notice}</div>}

      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-sm">
          <span className="block text-slate-600">{strings.approvals.typeLabel}</span>
          <select className="mt-1 rounded border px-2 py-1" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
            {visibleTypes.map((v) => <option key={v} value={v}>{v ? TYPE_LABELS[v] : strings.approvals.allTypes}</option>)}
          </select>
        </label>
        <label className="text-sm">
          <span className="block text-slate-600">{strings.approvals.statusLabel}</span>
          <select className="mt-1 rounded border px-2 py-1" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="pending">{strings.approvals.statusPending}</option>
            <option value="submitted">{strings.approvals.statusSubmitted}</option>
            <option value="pending_approval">{strings.approvals.statusPendingApproval}</option>
            <option value="pending_review">{strings.approvals.statusPendingReview}</option>
            <option value="approved">{strings.approvals.statusApproved}</option>
            <option value="declined">{strings.approvals.statusDeclined}</option>
            <option value="rejected">{strings.approvals.statusRejected}</option>
          </select>
        </label>
        <button className="rounded border px-3 py-1 text-sm" onClick={() => void load()} disabled={loading}>{strings.approvals.refresh}</button>
      </div>

      <div className="rounded border p-3 space-y-2">
        <div className="flex flex-wrap gap-2 items-end">
          <label className="text-sm flex-1">
            <span className="block text-slate-600">{strings.approvals.bulkReasonLabel}</span>
            <input className="mt-1 w-full rounded border px-2 py-1" value={notes["__bulk__"] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, __bulk__: e.target.value }))} />
          </label>
          <button className="rounded bg-green-700 px-3 py-1 text-sm text-white disabled:opacity-50" disabled={busyKey === "__bulk__"} onClick={() => void bulkTimeOff("approve")}>{strings.approvals.bulkApprove}</button>
          <button className="rounded bg-red-700 px-3 py-1 text-sm text-white disabled:opacity-50" disabled={busyKey === "__bulk__"} onClick={() => void bulkTimeOff("decline")}>{strings.approvals.bulkDecline}</button>
        </div>
      </div>

      {loading ? <p className="text-sm text-slate-600">{strings.approvals.loading}</p> : items.length === 0 ? <p className="text-sm text-slate-600">{strings.approvals.empty}</p> : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm border">
            <thead className="bg-slate-50">
              <tr>
                <th className="border px-2 py-1">{strings.approvals.colSel}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colType}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colRequester}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colDates}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colSummary}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colStatus}</th>
                <th className="border px-2 py-1 text-left">{strings.approvals.colReason}</th>
                <th className="border px-2 py-1">{strings.approvals.colActions}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const k = keyOf(it);
                const isBusy = busyKey === k;
                const dates = it.date_start === it.date_end ? (it.date_start ?? "—") : `${it.date_start ?? "?"} → ${it.date_end ?? "?"}`;
                return (
                  <tr key={k} className="align-top">
                    <td className="border px-2 py-1 text-center">
                      {it.item_type === "time_off" ? (
                        <input aria-label={t(strings.approvals.selectTimeOff, { id: it.id })} type="checkbox" checked={!!selected[k]} onChange={(e) => setSelected((s) => ({ ...s, [k]: e.target.checked }))} />
                      ) : null}
                    </td>
                    <td className="border px-2 py-1">{TYPE_LABELS[it.item_type] ?? it.item_type}</td>
                    <td className="border px-2 py-1">{it.requester_name ?? (it.employee_id ? `#${it.employee_id}` : "—")}</td>
                    <td className="border px-2 py-1">{dates}</td>
                    <td className="border px-2 py-1">{it.summary}</td>
                    <td className="border px-2 py-1">{it.status}</td>
                    <td className="border px-2 py-1">
                      <input className="w-40 rounded border px-2 py-1" value={notes[k] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, [k]: e.target.value }))} placeholder={strings.approvals.notePlaceholder} />
                    </td>
                    <td className="border px-2 py-1 whitespace-nowrap space-x-1">
                      <button className="rounded bg-green-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy} onClick={() => void decide(it, "approve")}>{strings.approvals.approve}</button>
                      <button className="rounded bg-red-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy} onClick={() => void decide(it, "decline")}>{strings.approvals.decline}</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
