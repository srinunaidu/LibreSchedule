// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";


import { forecastsApi, type ForecastRun, type ForecastRow, type ForecastEvaluation, type ForecastOverride } from "../api/forecasts";
import { orgApi } from "../api/org";
import { strings } from "../i18n/strings";

type SiteOpt = { id: number; name: string };

function fmtDate(d: string) {
  return d;
}

function num(v: number | null | undefined, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return Number(v).toFixed(digits);
}

function SimpleChart({ rows }: { rows: ForecastRow[] }) {
  if (rows.length === 0) return <p className="text-sm text-slate-500">{strings.forecast.noForecasts}</p>;
  // aggregate by date
  const byDate = new Map<string, { model: number; effective: number; p10: number; p90: number }>();
  for (const r of rows) {
    const cur = byDate.get(r.date) ?? { model: 0, effective: 0, p10: 0, p90: 0 };
    cur.model += r.required_headcount;
    cur.effective += r.effective_required_headcount;
    cur.p10 += r.p10;
    cur.p90 += r.p90;
    byDate.set(r.date, cur);
  }
  const data = Array.from(byDate.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  const maxY = Math.max(1, ...data.map(([, v]) => Math.max(v.p90, v.model, v.effective)));
  const w = 800;
  const h = 220;
  const pad = 28;
  const innerW = w - pad * 2;
  const innerH = h - pad * 2;
  const x = (i: number) => pad + (i * innerW) / Math.max(1, data.length - 1);
  const y = (v: number) => pad + innerH - (v / maxY) * innerH;
  const line = (vals: number[]) => vals.map((v, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const upper = data.map(([, dv], i) => [x(i), y(dv.p90)] as const);
  const lower = [...data].map(([, dv], i) => [x(i), y(dv.p10)] as const).reverse();
  const band = `M ${upper.map((p) => p.join(",")).join(" L ")} L ${lower.map((p) => p.join(",")).join(" L ")} Z`;
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full min-w-[640px] rounded border bg-white" role="img" aria-label={strings.forecast.chartTitle}>
        <path d={band} fill="#bfdbfe" opacity="0.6" />
        <path d={line(data.map(([, v]) => v.model))} fill="none" stroke="#2563eb" strokeWidth="2" />
        <path d={line(data.map(([, v]) => v.effective))} fill="none" stroke="#16a34a" strokeWidth="2" strokeDasharray="4 3" />
        {data.map(([d, v], i) => (
          <g key={d}>
            <circle cx={x(i)} cy={y(v.model)} r="2.5" fill="#2563eb" />
            <text x={x(i)} y={h - 6} textAnchor="middle" fontSize="9" fill="#475569">{d.slice(5)}</text>
          </g>
        ))}
        <text x={pad} y={14} fontSize="10" fill="#2563eb">Model</text>
        <text x={pad + 45} y={14} fontSize="10" fill="#16a34a">Effective</text>
        <text x={pad + 100} y={14} fontSize="10" fill="#64748b">{strings.forecast.p10p90}</text>
      </svg>
    </div>
  );
}

export function ForecastPage() {
  const [sites, setSites] = useState<SiteOpt[]>([]);
  const [runs, setRuns] = useState<ForecastRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [forecasts, setForecasts] = useState<ForecastRow[]>([]);
  const [evals, setEvals] = useState<ForecastEvaluation[]>([]);
  const [overrides, setOverrides] = useState<ForecastOverride[]>([]);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // run dialog
  const [runSiteId, setRunSiteId] = useState<string>("");
  const [horizonWeeks, setHorizonWeeks] = useState<number>(4);
  const [running, setRunning] = useState(false);

  // override editor
  const [ovTeam, setOvTeam] = useState("");
  const [ovRole, setOvRole] = useState("");
  const [ovBlock, setOvBlock] = useState("");
  const [ovDate, setOvDate] = useState("");
  const [ovValue, setOvValue] = useState("0");
  const [ovReason, setOvReason] = useState("");

  const selectedRun = useMemo(() => runs.find((r) => r.id === selectedRunId) ?? null, [runs, selectedRunId]);

  async function loadRuns(selectId?: number | null) {
    setLoading(true);
    setError(null);
    const [runsRes, sitesRes] = await Promise.all([
      forecastsApi.listRuns({ page: 1, page_size: 50 }),
      orgApi.list("sites", { page: 1, page_size: 200 }),
    ]);
    if (!runsRes.ok) { setError((runsRes as any).error ?? runsRes); setLoading(false); return; }
    setRuns(runsRes.data.items);
    if (sitesRes.ok) setSites((sitesRes.data.items as any[]).map((s: any) => ({ id: Number(s.id), name: String(s.name) })));
    const nextId = selectId ?? selectedRunId ?? runsRes.data.items[0]?.id ?? null;
    setSelectedRunId(nextId);
    setLoading(false);
  }

  async function loadDetails(runId: number) {
    setDetailLoading(true);
    const [fRes, eRes, oRes] = await Promise.all([
      forecastsApi.listForecasts({ run_id: runId, page: 1, page_size: 200 }),
      forecastsApi.listEvaluations({ run_id: runId, page: 1, page_size: 200 }),
      forecastsApi.listOverrides({ page: 1, page_size: 200 }),
    ]);
    if (fRes.ok) setForecasts(fRes.data.items); else setError((fRes as any).error ?? fRes);
    if (eRes.ok) setEvals(eRes.data.items);
    if (oRes.ok) setOverrides(oRes.data.items);
    setDetailLoading(false);
  }

  useEffect(() => { void loadRuns(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (selectedRunId) void loadDetails(selectedRunId); }, [selectedRunId]);

  // Poll while queued/running
  useEffect(() => {
    if (!selectedRun || (selectedRun.status !== "queued" && selectedRun.status !== "running")) return;
    const t = setInterval(() => { void loadRuns(selectedRun.id); }, 3000);
    return () => clearInterval(t);
  }, [selectedRun?.id, selectedRun?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  async function onRun() {
    setRunning(true);
    setError(null);
    setNotice(null);
    const key = (globalThis.crypto?.randomUUID?.() ?? `fc-${Date.now()}-${Math.random()}`);
    const res = await forecastsApi.createRun(
      { site_id: runSiteId ? Number(runSiteId) : null, horizon_weeks: horizonWeeks, method: "dow_trend" },
      key,
    );
    setRunning(false);
    if (!res.ok) { setError((res as any).error ?? res); return; }
    setNotice(strings.forecast.runStarted);
    await loadRuns(res.data.run.id);
  }

  async function onCancel() {
    if (!selectedRun) return;
    const res = await forecastsApi.cancelRun(selectedRun.id);
    if (!res.ok) { setError((res as any).error ?? res); return; }
    setNotice(strings.forecast.cancelled);
    await loadRuns(selectedRun.id);
  }

  async function onSaveOverride() {
    setError(null);
    const body = {
      team_id: Number(ovTeam), job_role_id: Number(ovRole), shift_block_id: Number(ovBlock),
      date: ovDate, required_headcount: Number(ovValue), reason: ovReason || null,
    };
    const res = await forecastsApi.upsertOverride(body);
    if (!res.ok) { setError((res as any).error ?? res); return; }
    setNotice(strings.forecast.overrideSaved);
    if (selectedRunId) await loadDetails(selectedRunId);
  }

  async function onDeleteOverride(id: number) {
    const res = await forecastsApi.deleteOverride(id);
    if (!res.ok) { setError((res as any).error ?? res); return; }
    setNotice(strings.forecast.overrideDeleted);
    if (selectedRunId) await loadDetails(selectedRunId);
  }

  if (loading) return <div className="p-4 text-sm text-slate-600">{strings.forecast.loading}</div>;
  if ((error as any)?.status === 403) return <div className="p-4 rounded border border-red-200 bg-red-50 text-red-800">{strings.forecast.forbidden}</div>;

  const evalSummary = selectedRun ? { mae: selectedRun.mae, wmape: selectedRun.wmape, bias: selectedRun.bias } : null;
  const sparse = (selectedRun?.params?.methods_seen as string[] | undefined)?.includes("dow_median");

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{strings.forecast.title}</h1>
        <p className="text-sm text-slate-600">Deterministic demand forecast (B15).</p>
      </div>
      {notice && <div className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">{notice}</div>}
      {error && (error as any).status !== 403 ? <div className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{String((error as any).detail ?? (error as any).message ?? "Error")}</div> : null}

      <section className="rounded border bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold">{strings.forecast.runTitle}</h2>
        <div className="flex flex-wrap gap-3 items-end">
          <label className="text-sm">
            <div className="mb-1 text-slate-600">{strings.forecast.siteLabel}</div>
            <select className="rounded border px-2 py-1" value={runSiteId} onChange={(e) => setRunSiteId(e.target.value)}>
              <option value="">{strings.forecast.allSites}</option>
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label className="text-sm">
            <div className="mb-1 text-slate-600">{strings.forecast.horizonWeeks}</div>
            <input className="w-24 rounded border px-2 py-1" type="number" min={1} max={12} value={horizonWeeks}
              onChange={(e) => setHorizonWeeks(Number(e.target.value))} />
          </label>
          <button className="rounded bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50" disabled={running} onClick={() => void onRun()}>
            {running ? strings.forecast.loading : strings.forecast.runAction}
          </button>
          {selectedRun && (selectedRun.status === "queued" || selectedRun.status === "running") && (
            <button className="rounded border px-3 py-2 text-sm" onClick={() => void onCancel()}>{strings.forecast.cancel}</button>
          )}
        </div>
        <p className="text-xs text-slate-500">Method: day-of-week median + damped trend (numpy). Bounds: 1–12 weeks. {sparse ? <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-amber-800">{strings.forecast.fallback}</span> : null}</p>
      </section>

      <section className="rounded border bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold">{strings.forecast.historyTitle}</h2>
        {runs.length === 0 ? <p className="text-sm text-slate-500">{strings.forecast.noRuns}</p> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="border-b text-left text-slate-600">
                <th className="py-2 pr-3">ID</th><th className="py-2 pr-3">{strings.forecast.siteLabel}</th><th className="py-2 pr-3">{strings.forecast.horizon}</th><th className="py-2 pr-3">{strings.forecast.status}</th><th className="py-2 pr-3">MAE</th><th className="py-2 pr-3">WMAPE</th><th className="py-2 pr-3">{strings.forecast.createdAt}</th>
              </tr></thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id} className={`border-b cursor-pointer ${selectedRunId === r.id ? "bg-slate-50" : ""}`} onClick={() => setSelectedRunId(r.id)}>
                    <td className="py-2 pr-3 font-mono">{r.id}</td>
                    <td className="py-2 pr-3">{r.site_id ?? strings.forecast.allSites}</td>
                    <td className="py-2 pr-3">{fmtDate(r.horizon_start)} → {fmtDate(r.horizon_end)}</td>
                    <td className="py-2 pr-3">{r.status}</td>
                    <td className="py-2 pr-3">{num(r.mae)}</td>
                    <td className="py-2 pr-3">{r.wmape == null ? "—" : `${(r.wmape * 100).toFixed(1)}%`}</td>
                    <td className="py-2 pr-3">{new Date(r.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded border bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold">{strings.forecast.chartTitle}</h2>
        {!selectedRun ? <p className="text-sm text-slate-500">{strings.forecast.selectRun}</p> : detailLoading ? <p className="text-sm text-slate-500">{strings.forecast.loading}</p> : <SimpleChart rows={forecasts} />}
      </section>

      <section className="rounded border bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold">{strings.forecast.accuracyTitle}</h2>
        {evalSummary ? (
          <div className="flex flex-wrap gap-4 text-sm">
            <div><span className="text-slate-500">MAE:</span> <span className="font-medium">{num(evalSummary.mae)}</span></div>
            <div><span className="text-slate-500">WMAPE:</span> <span className="font-medium">{evalSummary.wmape == null ? "—" : `${(evalSummary.wmape * 100).toFixed(2)}%`}</span></div>
            <div><span className="text-slate-500">Bias:</span> <span className="font-medium">{num(evalSummary.bias)}</span></div>
            <div className="text-slate-500">({evals.length} eval rows shown)</div>
          </div>
        ) : <p className="text-sm text-slate-500">{strings.forecast.selectRun}</p>}
        {evals.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="border-b text-left text-slate-600"><th className="py-1 pr-3">{strings.forecast.date}</th><th className="py-1 pr-3">Team</th><th className="py-1 pr-3">Role</th><th className="py-1 pr-3">Block</th><th className="py-1 pr-3">{strings.forecast.predicted}</th><th className="py-1 pr-3">{strings.forecast.actual}</th><th className="py-1 pr-3">Abs err</th></tr></thead>
              <tbody>{evals.slice(0, 50).map((e) => (
                <tr key={e.id} className="border-b"><td className="py-1 pr-3">{e.eval_date}</td><td className="py-1 pr-3">{e.team_id}</td><td className="py-1 pr-3">{e.job_role_id}</td><td className="py-1 pr-3">{e.shift_block_id}</td><td className="py-1 pr-3">{num(e.predicted)}</td><td className="py-1 pr-3">{e.actual}</td><td className="py-1 pr-3">{num(e.abs_error)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded border bg-white p-4 space-y-3">
        <h2 className="text-base font-semibold">{strings.forecast.overridesTitle}</h2>
        <div className="flex flex-wrap gap-2 items-end text-sm">
          <label><div className="text-slate-600">Team ID</div><input className="w-24 rounded border px-2 py-1" value={ovTeam} onChange={(e) => setOvTeam(e.target.value)} /></label>
          <label><div className="text-slate-600">Role ID</div><input className="w-24 rounded border px-2 py-1" value={ovRole} onChange={(e) => setOvRole(e.target.value)} /></label>
          <label><div className="text-slate-600">Block ID</div><input className="w-24 rounded border px-2 py-1" value={ovBlock} onChange={(e) => setOvBlock(e.target.value)} /></label>
          <label><div className="text-slate-600">{strings.forecast.date}</div><input className="rounded border px-2 py-1" type="date" value={ovDate} onChange={(e) => setOvDate(e.target.value)} /></label>
          <label><div className="text-slate-600">{strings.forecast.requiredHeadcount}</div><input className="w-24 rounded border px-2 py-1" type="number" min={0} value={ovValue} onChange={(e) => setOvValue(e.target.value)} /></label>
          <label><div className="text-slate-600">{strings.forecast.reason}</div><input className="w-48 rounded border px-2 py-1" value={ovReason} onChange={(e) => setOvReason(e.target.value)} /></label>
          <button className="rounded bg-slate-900 px-3 py-2 text-white" onClick={() => void onSaveOverride()}>Save</button>
        </div>
        {overrides.length === 0 ? <p className="text-sm text-slate-500">{strings.forecast.noOverrides}</p> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="border-b text-left text-slate-600"><th className="py-1 pr-3">Date</th><th className="py-1 pr-3">Team</th><th className="py-1 pr-3">Role</th><th className="py-1 pr-3">Block</th><th className="py-1 pr-3">{strings.forecast.requiredHeadcount}</th><th className="py-1 pr-3">{strings.forecast.reason}</th><th className="py-1 pr-3"></th></tr></thead>
              <tbody>{overrides.map((o) => (
                <tr key={o.id} className="border-b">
                  <td className="py-1 pr-3">{o.date}</td><td className="py-1 pr-3">{o.team_id}</td><td className="py-1 pr-3">{o.job_role_id}</td><td className="py-1 pr-3">{o.shift_block_id}</td>
                  <td className="py-1 pr-3 font-medium">{o.required_headcount}</td><td className="py-1 pr-3">{o.reason ?? "—"}</td>
                  <td className="py-1 pr-3"><button className="text-red-700 underline" onClick={() => void onDeleteOverride(o.id)}>Remove</button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {forecasts.some((f) => f.is_override) && <p className="text-xs text-amber-700">Overridden cells are applied as effective values in forecast reads.</p>}
      </section>
    </div>
  );
}
