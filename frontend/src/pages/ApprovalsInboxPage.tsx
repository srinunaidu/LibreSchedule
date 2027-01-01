// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from "react";

import { apiClient } from "../api/client";
import { strings } from "../i18n/strings";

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
        else setError((res.error as any)?.detail || "Failed to load approvals inbox.");
        setItems([]);
      } else {
        setItems((((res.data as any)?.items) ?? []) as InboxItem[]);
      }
    } catch {
      setError("Failed to load approvals inbox.");
    } finally {
      setLoading(false);
    }
  }, [typeFilter, statusFilter]);

  useEffect(() => { void load(); }, [load]);

  async function decide(it: InboxItem, action: "approve" | "decline") {
    const k = keyOf(it);
    const note = (notes[k] ?? "").trim() || undefined;
    if (action === "decline" && !note) {
      setError("A reason is required to decline.");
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
        setError((res.error as any)?.detail || "Decision failed.");
      } else {
        setNotice(`${TYPE_LABELS[it.item_type] ?? it.item_type} #${it.id} ${action}d.`);
      }
    } catch {
      setItems(prev);
      setError("Decision failed.");
    } finally {
      setBusyKey(null);
    }
  }

  async function bulkTimeOff(action: "approve" | "decline") {
    const ids = items.filter((i) => i.item_type === "time_off" && selected[keyOf(i)]).map((i) => i.id);
    if (ids.length === 0) { setError("Select at least one time-off request."); return; }
    const note = (notes["__bulk__"] ?? "").trim() || undefined;
    if (action === "decline" && !note) { setError("A reason is required to decline."); return; }
    setBusyKey("__bulk__");
    setError(null);
    setNotice(null);
    try {
      const res = await apiClient.POST("/api/v1/approvals/inbox/time-off/bulk" as any, {
        body: { action, ids, decision_note: note } as any,
      });
      if (res.error) {
        setError((res.error as any)?.detail || "Bulk decision failed.");
      } else {
        const data = res.data as any;
        setNotice(`Bulk ${action}: ${data.succeeded} succeeded, ${data.failed} failed.`);
        void load();
      }
    } catch {
      setError("Bulk decision failed.");
    } finally {
      setBusyKey(null);
    }
  }

  const visibleTypes = ["", "time_off", "swap", "giveaway", "open_shift_claim", "availability_change"];

  return (
    <main className="p-6 space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Approvals inbox</h1>
        <p className="text-sm text-slate-600">Review pending time-off, swaps, and schedule change requests.</p>
      </div>

      {error && <div role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">{notice}</div>}

      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-sm">
          <span className="block text-slate-600">Type</span>
          <select className="mt-1 rounded border px-2 py-1" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
            {visibleTypes.map((v) => <option key={v} value={v}>{v ? TYPE_LABELS[v] : "All types"}</option>)}
          </select>
        </label>
        <label className="text-sm">
          <span className="block text-slate-600">Status</span>
          <select className="mt-1 rounded border px-2 py-1" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="pending">Pending / pending approval</option>
            <option value="submitted">Submitted (time-off)</option>
            <option value="pending_approval">Pending approval (swaps)</option>
            <option value="pending_review">Pending review (changes)</option>
            <option value="approved">Approved</option>
            <option value="declined">Declined</option>
            <option value="rejected">Rejected</option>
          </select>
        </label>
        <button className="rounded border px-3 py-1 text-sm" onClick={() => void load()} disabled={loading}>Refresh</button>
      </div>

      <div className="rounded border p-3 space-y-2">
        <div className="flex flex-wrap gap-2 items-end">
          <label className="text-sm flex-1">
            <span className="block text-slate-600">Bulk time-off reason (required for decline)</span>
            <input className="mt-1 w-full rounded border px-2 py-1" value={notes["__bulk__"] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, __bulk__: e.target.value }))} />
          </label>
          <button className="rounded bg-green-700 px-3 py-1 text-sm text-white disabled:opacity-50" disabled={busyKey === "__bulk__"} onClick={() => void bulkTimeOff("approve")}>Bulk approve time-off</button>
          <button className="rounded bg-red-700 px-3 py-1 text-sm text-white disabled:opacity-50" disabled={busyKey === "__bulk__"} onClick={() => void bulkTimeOff("decline")}>Bulk decline time-off</button>
        </div>
      </div>

      {loading ? <p className="text-sm text-slate-600">Loading…</p> : items.length === 0 ? <p className="text-sm text-slate-600">No items.</p> : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm border">
            <thead className="bg-slate-50">
              <tr>
                <th className="border px-2 py-1">Sel</th>
                <th className="border px-2 py-1 text-left">Type</th>
                <th className="border px-2 py-1 text-left">Requester</th>
                <th className="border px-2 py-1 text-left">Dates</th>
                <th className="border px-2 py-1 text-left">Summary</th>
                <th className="border px-2 py-1 text-left">Status</th>
                <th className="border px-2 py-1 text-left">Reason / note</th>
                <th className="border px-2 py-1">Actions</th>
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
                        <input aria-label={`Select time-off ${it.id}`} type="checkbox" checked={!!selected[k]} onChange={(e) => setSelected((s) => ({ ...s, [k]: e.target.checked }))} />
                      ) : null}
                    </td>
                    <td className="border px-2 py-1">{TYPE_LABELS[it.item_type] ?? it.item_type}</td>
                    <td className="border px-2 py-1">{it.requester_name ?? (it.employee_id ? `#${it.employee_id}` : "—")}</td>
                    <td className="border px-2 py-1">{dates}</td>
                    <td className="border px-2 py-1">{it.summary}</td>
                    <td className="border px-2 py-1">{it.status}</td>
                    <td className="border px-2 py-1">
                      <input className="w-40 rounded border px-2 py-1" value={notes[k] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, [k]: e.target.value }))} placeholder="Note / reason" />
                    </td>
                    <td className="border px-2 py-1 whitespace-nowrap space-x-1">
                      <button className="rounded bg-green-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy} onClick={() => void decide(it, "approve")}>Approve</button>
                      <button className="rounded bg-red-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy} onClick={() => void decide(it, "decline")}>Decline</button>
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
