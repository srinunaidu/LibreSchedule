// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useState } from "react";

import { apiClient } from "../api/client";
import { strings } from "../i18n/strings";

type OpenShift = {
  id: number;
  schedule_id: number;
  schedule_status: string;
  site_id: number;
  week_start: string;
  employee_id: number | null;
  shift_template_id: number;
  date: string;
  source: string;
  locked: boolean;
  team_id: number | null;
  role_id: number | null;
  shift_block_id: number | null;
};

export function OpenShiftsPage() {
  const [siteId, setSiteId] = useState("");
  const [weekStart, setWeekStart] = useState("");
  const [items, setItems] = useState<OpenShift[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [assignTo, setAssignTo] = useState<Record<number, string>>({});
  const today = new Date().toISOString().slice(0, 10);

  const load = useCallback(async () => {
    if (!siteId || !weekStart) { setError("Site ID and week start are required."); return; }
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.GET("/api/v1/open-shifts" as any, {
        params: { query: { site_id: Number(siteId), week_start: weekStart, limit: 200, offset: 0 } } as any,
      });
      if (res.error) {
        const status = (res.response as any)?.status;
        if (status === 403) setError(strings.errors.forbiddenBody);
        else setError((res.error as any)?.detail || "Failed to load open shifts.");
        setItems([]);
      } else {
        setItems((((res.data as any)?.items) ?? []) as OpenShift[]);
      }
    } catch {
      setError("Failed to load open shifts.");
    } finally {
      setLoading(false);
    }
  }, [siteId, weekStart]);

  async function assign(it: OpenShift) {
    const emp = Number(assignTo[it.id]);
    if (!emp) { setError("Enter an employee ID to assign."); return; }
    setBusyId(it.id); setError(null); setNotice(null);
    try {
      const res = await apiClient.POST("/api/v1/open-shifts/{assignment_id}/assign" as any, {
        params: { path: { assignment_id: it.id } } as any,
        body: { employee_id: emp } as any,
      });
      if (res.error) setError((res.error as any)?.detail || "Assign failed.");
      else { setNotice(`Assigned employee ${emp} to open shift #${it.id}.`); void load(); }
    } catch { setError("Assign failed."); } finally { setBusyId(null); }
  }

  async function discard(it: OpenShift) {
    setBusyId(it.id); setError(null); setNotice(null);
    try {
      const res = await apiClient.POST("/api/v1/open-shifts/{assignment_id}/discard" as any, {
        params: { path: { assignment_id: it.id } } as any,
      });
      if (res.error) setError((res.error as any)?.detail || "Discard failed.");
      else { setNotice(`Discarded open shift #${it.id}.`); void load(); }
    } catch { setError("Discard failed."); } finally { setBusyId(null); }
  }

  async function makeOpenPool(it: OpenShift) {
    setBusyId(it.id); setError(null); setNotice(null);
    try {
      const res = await apiClient.POST("/api/v1/open-shifts/{assignment_id}/make-open-pool" as any, {
        params: { path: { assignment_id: it.id } } as any,
      });
      if (res.error) setError((res.error as any)?.detail || "Make open-pool failed.");
      else { setNotice(`Marked #${it.id} as open pool.`); void load(); }
    } catch { setError("Make open-pool failed."); } finally { setBusyId(null); }
  }

  return (
    <main className="p-6 space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Open shifts</h1>
        <p className="text-sm text-slate-600">Manage open/unfilled slots for a site and week. Draft schedules only for discard; published edits use a draft version.</p>
      </div>

      {error && <div role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>}
      {notice && <div className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">{notice}</div>}

      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-sm">
          <span className="block text-slate-600">Site ID</span>
          <input className="mt-1 rounded border px-2 py-1" value={siteId} onChange={(e) => setSiteId(e.target.value)} />
        </label>
        <label className="text-sm">
          <span className="block text-slate-600">Week start (YYYY-MM-DD, Monday)</span>
          <input className="mt-1 rounded border px-2 py-1" value={weekStart} onChange={(e) => setWeekStart(e.target.value)} placeholder="2026-01-05" />
        </label>
        <button className="rounded border px-3 py-1 text-sm" onClick={() => void load()} disabled={loading}>Load</button>
      </div>

      {loading ? <p className="text-sm text-slate-600">Loading…</p> : items.length === 0 ? <p className="text-sm text-slate-600">No open shifts found.</p> : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm border">
            <thead className="bg-slate-50">
              <tr>
                <th className="border px-2 py-1">ID</th>
                <th className="border px-2 py-1">Date</th>
                <th className="border px-2 py-1">Shift template</th>
                <th className="border px-2 py-1">Source</th>
                <th className="border px-2 py-1">Schedule</th>
                <th className="border px-2 py-1">Assign employee</th>
                <th className="border px-2 py-1">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const isBusy = busyId === it.id;
                const isPast = it.date < today;
                return (
                  <tr key={it.id}>
                    <td className="border px-2 py-1">{it.id}</td>
                    <td className="border px-2 py-1">{it.date}{isPast ? <span className="ml-1 text-xs text-slate-500">(past)</span> : ""}</td>
                    <td className="border px-2 py-1">{it.shift_template_id}</td>
                    <td className="border px-2 py-1">{it.source}</td>
                    <td className="border px-2 py-1">{it.schedule_status} #{it.schedule_id}</td>
                    <td className="border px-2 py-1">
                      <input className="w-24 rounded border px-2 py-1" placeholder="Employee ID" value={assignTo[it.id] ?? ""} onChange={(e) => setAssignTo((m) => ({ ...m, [it.id]: e.target.value }))} />
                    </td>
                    <td className="border px-2 py-1 whitespace-nowrap space-x-1">
                      <button className="rounded bg-blue-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy || isPast} onClick={() => void assign(it)}>Assign</button>
                      <button className="rounded border px-2 py-1 disabled:opacity-50" disabled={isBusy || it.schedule_status !== "draft" || isPast} onClick={() => void makeOpenPool(it)}>Make open pool</button>
                      <button className="rounded bg-red-700 px-2 py-1 text-white disabled:opacity-50" disabled={isBusy || it.schedule_status !== "draft" || isPast} onClick={() => void discard(it)}>Discard</button>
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
