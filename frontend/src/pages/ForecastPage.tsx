// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";

import {
  forecastsApi,
  type ForecastRun,
  type ForecastRow,
  type ForecastEvaluation,
  type ForecastOverride,
  type ForecastModel,
} from "../api/forecasts";
import { orgApi } from "../api/org";
import { Alert } from "../components/Alert";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router";
import { Badge } from "../components/ui";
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
  if (rows.length === 0) {
    return <p className="ls-muted ls-empty__message">{strings.forecast.noForecasts}</p>;
  }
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
  const line = (vals: number[]) =>
    vals.map((v, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const upper = data.map(([, dv], i) => [x(i), y(dv.p90)] as const);
  const lower = [...data].map(([, dv], i) => [x(i), y(dv.p10)] as const).reverse();
  const band = `M ${upper.map((p) => p.join(",")).join(" L ")} L ${lower.map((p) => p.join(",")).join(" L ")} Z`;
  return (
    <div className="ls-chart-wrap">
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="ls-forecast-chart"
        role="img"
        aria-label={strings.forecast.chartTitle}
      >
        <path d={band} fill="#bfdbfe" opacity="0.6" />
        <path d={line(data.map(([, v]) => v.model))} fill="none" stroke="#2563eb" strokeWidth="2" />
        <path
          d={line(data.map(([, v]) => v.effective))}
          fill="none"
          stroke="#16a34a"
          strokeWidth="2"
          strokeDasharray="4 3"
        />
        {data.map(([d, v], i) => (
          <g key={d}>
            <circle cx={x(i)} cy={y(v.model)} r="2.5" fill="#2563eb" />
            <text x={x(i)} y={h - 6} textAnchor="middle" fontSize="9" fill="#475569">
              {d.slice(5)}
            </text>
          </g>
        ))}
        <text x={pad} y={14} fontSize="10" fill="#2563eb">
          {strings.forecast.modelValue}
        </text>
        <text x={pad + 45} y={14} fontSize="10" fill="#16a34a">
          {strings.forecast.effective}
        </text>
        <text x={pad + 100} y={14} fontSize="10" fill="#64748b">
          {strings.forecast.p10p90}
        </text>
      </svg>
    </div>
  );
}

export function ForecastPage() {
  const [sites, setSites] = useState<SiteOpt[]>([]);
  const [models, setModels] = useState<ForecastModel[]>([]);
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
  const [modelId, setModelId] = useState<string>("");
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
    const [runsRes, sitesRes, modelsRes] = await Promise.all([
      forecastsApi.listRuns({ page: 1, page_size: 50 }),
      orgApi.list("sites", { page: 1, page_size: 200 }),
      forecastsApi.listModels(),
    ]);
    if (!runsRes.ok) {
      setError((runsRes as any).error ?? runsRes);
      setLoading(false);
      return;
    }
    setRuns(runsRes.data.items);
    if (sitesRes.ok) {
      setSites((sitesRes.data.items as any[]).map((s: any) => ({ id: Number(s.id), name: String(s.name) })));
    }
    if (modelsRes.ok) {
      setModels(modelsRes.data.items);
      // Default to empty (effective default) but keep list available.
    }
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
    if (fRes.ok) setForecasts(fRes.data.items);
    else setError((fRes as any).error ?? fRes);
    if (eRes.ok) setEvals(eRes.data.items);
    if (oRes.ok) setOverrides(oRes.data.items);
    setDetailLoading(false);
  }

  useEffect(() => {
    void loadRuns();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (selectedRunId) void loadDetails(selectedRunId);
  }, [selectedRunId]);

  // Poll while queued/running
  useEffect(() => {
    if (!selectedRun || (selectedRun.status !== "queued" && selectedRun.status !== "running")) return;
    const t = setInterval(() => {
      void loadRuns(selectedRun.id);
    }, 3000);
    return () => clearInterval(t);
  }, [selectedRun?.id, selectedRun?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  async function onRun() {
    setRunning(true);
    setError(null);
    setNotice(null);
    const key = globalThis.crypto?.randomUUID?.() ?? `fc-${Date.now()}-${Math.random()}`;
    const res = await forecastsApi.createRun(
      {
        site_id: runSiteId ? Number(runSiteId) : null,
        horizon_weeks: horizonWeeks,
        model_id: modelId || null,
      },
      key,
    );
    setRunning(false);
    if (!res.ok) {
      setError((res as any).error ?? res);
      return;
    }
    setNotice(strings.forecast.runStarted);
    await loadRuns(res.data.run.id);
  }

  async function onCancel() {
    if (!selectedRun) return;
    const res = await forecastsApi.cancelRun(selectedRun.id);
    if (!res.ok) {
      setError((res as any).error ?? res);
      return;
    }
    setNotice(strings.forecast.cancelled);
    await loadRuns(selectedRun.id);
  }

  async function onSaveOverride() {
    setError(null);
    const body = {
      team_id: Number(ovTeam),
      job_role_id: Number(ovRole),
      shift_block_id: Number(ovBlock),
      date: ovDate,
      required_headcount: Number(ovValue),
      reason: ovReason || null,
    };
    const res = await forecastsApi.upsertOverride(body);
    if (!res.ok) {
      setError((res as any).error ?? res);
      return;
    }
    setNotice(strings.forecast.overrideSaved);
    if (selectedRunId) await loadDetails(selectedRunId);
  }

  async function onDeleteOverride(id: number) {
    const res = await forecastsApi.deleteOverride(id);
    if (!res.ok) {
      setError((res as any).error ?? res);
      return;
    }
    setNotice(strings.forecast.overrideDeleted);
    if (selectedRunId) await loadDetails(selectedRunId);
  }

  if (loading) return <div className="ls-panel ls-muted">{strings.forecast.loading}</div>;
  if ((error as any)?.status === 403) {
    return <Alert kind="error">{strings.forecast.forbidden}</Alert>;
  }

  const evalSummary = selectedRun
    ? { mae: selectedRun.mae, wmape: selectedRun.wmape, bias: selectedRun.bias }
    : null;
  const sparse = (selectedRun?.params?.methods_seen as string[] | undefined)?.includes("dow_median");

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={strings.forecast.title}
        description={strings.forecast.subtitle}
        actions={<Link className="ls-button ls-button--secondary" to="/settings#settings-forecast-model-selection">{strings.settingsPage.configure}</Link>}
      />

      {notice ? (
        <div className="ls-alert ls-alert--success" role="status">
          {notice}
        </div>
      ) : null}
      {error && (error as any).status !== 403 ? (
        <div className="ls-alert ls-alert--error" role="alert">
          {String((error as any).detail ?? (error as any).message ?? strings.forecast.loadError)}
        </div>
      ) : null}

      <section className="ls-panel">
        <div className="ls-panel__header">
          <div>
            <h2 className="ls-panel__title">{strings.forecast.runTitle}</h2>
            <p className="ls-panel__desc">{strings.forecast.subtitle}</p>
          </div>
        </div>
        <div className="ls-toolbar ls-mb-4">
          <div className="ls-field">
            <label className="ls-label" htmlFor="forecast-site">
              {strings.forecast.siteLabel}
            </label>
            <select
              id="forecast-site"
              className="ls-select"
              value={runSiteId}
              onChange={(e) => setRunSiteId(e.target.value)}
            >
              <option value="">{strings.forecast.allSites}</option>
              {sites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="forecast-horizon">
              {strings.forecast.horizonWeeks}
            </label>
            <input
              id="forecast-horizon"
              className="ls-input"
              type="number"
              min={1}
              max={12}
              value={horizonWeeks}
              onChange={(e) => setHorizonWeeks(Number(e.target.value))}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="forecast-model">
              {strings.forecast.modelLabel}
            </label>
            <select
              id="forecast-model"
              className="ls-select"
              value={modelId}
              onChange={(e) => setModelId(e.target.value)}
            >
              <option value="">{strings.forecast.modelDefault}</option>
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>
          <div className="ls-row-actions">
            <button
              className="ls-button ls-button--primary"
              type="button"
              disabled={running}
              onClick={() => void onRun()}
            >
              {running ? strings.forecast.loading : strings.forecast.runAction}
            </button>
            {selectedRun && (selectedRun.status === "queued" || selectedRun.status === "running") ? (
              <button
                className="ls-button ls-button--secondary"
                type="button"
                onClick={() => void onCancel()}
              >
                {strings.forecast.cancel}
              </button>
            ) : null}
          </div>
        </div>
        <p className="ls-field-hint">
          {strings.forecast.methodNote}{" "}
          {sparse ? (
            <Badge tone="warning">
              {strings.forecast.fallback}
              {selectedRun?.model_id ? ` (${selectedRun.model_id})` : ""}
            </Badge>
          ) : null}
        </p>
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h2 className="ls-panel__title">{strings.forecast.historyTitle}</h2>
        </div>
        {runs.length === 0 ? (
          <p className="ls-muted">{strings.forecast.noRuns}</p>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>{strings.forecast.siteLabel}</th>
                  <th>{strings.forecast.horizon}</th>
                  <th>{strings.forecast.modelLabel}</th>
                  <th>{strings.forecast.status}</th>
                  <th>{strings.forecast.mae}</th>
                  <th>{strings.forecast.wmape}</th>
                  <th>{strings.forecast.createdAt}</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr
                    key={r.id}
                    className={selectedRunId === r.id ? "ls-table__row--selected" : undefined}
                    onClick={() => setSelectedRunId(r.id)}
                  >
                    <td className="ls-mono">{r.id}</td>
                    <td>{r.site_id ?? strings.forecast.allSites}</td>
                    <td>
                      {fmtDate(r.horizon_start)} → {fmtDate(r.horizon_end)}
                    </td>
                    <td className="ls-mono">{r.model_id ?? r.method}</td>
                    <td>
                      <Badge
                        tone={
                          r.status === "succeeded"
                            ? "success"
                            : r.status === "failed"
                              ? "danger"
                              : "warning"
                        }
                      >
                        {r.status}
                      </Badge>
                    </td>
                    <td>{num(r.mae)}</td>
                    <td>{r.wmape == null ? "—" : `${(r.wmape * 100).toFixed(1)}%`}</td>
                    <td>{new Date(r.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h2 className="ls-panel__title">{strings.forecast.chartTitle}</h2>
        </div>
        {!selectedRun ? (
          <p className="ls-muted">{strings.forecast.selectRun}</p>
        ) : detailLoading ? (
          <p className="ls-muted">{strings.forecast.loading}</p>
        ) : (
          <SimpleChart rows={forecasts} />
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h2 className="ls-panel__title">{strings.forecast.accuracyTitle}</h2>
        </div>
        {evalSummary ? (
          <div className="ls-toolbar ls-mb-4">
            <div className="ls-kv-inline">
              <span className="ls-muted">{strings.forecast.mae}:</span>{" "}
              <strong>{num(evalSummary.mae)}</strong>
            </div>
            <div className="ls-kv-inline">
              <span className="ls-muted">{strings.forecast.wmape}:</span>{" "}
              <strong>
                {evalSummary.wmape == null ? "—" : `${(evalSummary.wmape * 100).toFixed(2)}%`}
              </strong>
            </div>
            <div className="ls-kv-inline">
              <span className="ls-muted">{strings.forecast.bias}:</span>{" "}
              <strong>{num(evalSummary.bias)}</strong>
            </div>
            <Badge tone="info">{`${evals.length} ${strings.forecast.evalRows}`}</Badge>
          </div>
        ) : (
          <p className="ls-muted">{strings.forecast.selectRun}</p>
        )}
        {evals.length > 0 ? (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{strings.forecast.date}</th>
                  <th>{strings.forecast.team}</th>
                  <th>{strings.forecast.role}</th>
                  <th>{strings.forecast.block}</th>
                  <th>{strings.forecast.predicted}</th>
                  <th>{strings.forecast.actual}</th>
                  <th>{strings.forecast.absErr}</th>
                </tr>
              </thead>
              <tbody>
                {evals.slice(0, 50).map((e) => (
                  <tr key={e.id}>
                    <td>{e.eval_date}</td>
                    <td>{e.team_id}</td>
                    <td>{e.job_role_id}</td>
                    <td>{e.shift_block_id}</td>
                    <td>{num(e.predicted)}</td>
                    <td>{e.actual}</td>
                    <td>{num(e.abs_error)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h2 className="ls-panel__title">{strings.forecast.overridesTitle}</h2>
        </div>
        <div className="ls-toolbar ls-mb-4">
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-team">
              {strings.forecast.teamId}
            </label>
            <input
              id="ov-team"
              className="ls-input ls-input--sm"
              value={ovTeam}
              onChange={(e) => setOvTeam(e.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-role">
              {strings.forecast.roleId}
            </label>
            <input
              id="ov-role"
              className="ls-input ls-input--sm"
              value={ovRole}
              onChange={(e) => setOvRole(e.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-block">
              {strings.forecast.blockId}
            </label>
            <input
              id="ov-block"
              className="ls-input ls-input--sm"
              value={ovBlock}
              onChange={(e) => setOvBlock(e.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-date">
              {strings.forecast.date}
            </label>
            <input
              id="ov-date"
              className="ls-input"
              type="date"
              value={ovDate}
              onChange={(e) => setOvDate(e.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-value">
              {strings.forecast.requiredHeadcount}
            </label>
            <input
              id="ov-value"
              className="ls-input ls-input--sm"
              type="number"
              min={0}
              value={ovValue}
              onChange={(e) => setOvValue(e.target.value)}
            />
          </div>
          <div className="ls-field">
            <label className="ls-label" htmlFor="ov-reason">
              {strings.forecast.reason}
            </label>
            <input
              id="ov-reason"
              className="ls-input"
              value={ovReason}
              onChange={(e) => setOvReason(e.target.value)}
            />
          </div>
          <button
            className="ls-button ls-button--primary"
            type="button"
            onClick={() => void onSaveOverride()}
          >
            {strings.common.save}
          </button>
        </div>
        {overrides.length === 0 ? (
          <p className="ls-muted">{strings.forecast.noOverrides}</p>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{strings.forecast.date}</th>
                  <th>{strings.forecast.team}</th>
                  <th>{strings.forecast.role}</th>
                  <th>{strings.forecast.block}</th>
                  <th>{strings.forecast.requiredHeadcount}</th>
                  <th>{strings.forecast.reason}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {overrides.map((o) => (
                  <tr key={o.id}>
                    <td>{o.date}</td>
                    <td>{o.team_id}</td>
                    <td>{o.job_role_id}</td>
                    <td>{o.shift_block_id}</td>
                    <td>
                      <strong>{o.required_headcount}</strong>
                    </td>
                    <td>{o.reason ?? "—"}</td>
                    <td>
                      <button
                        className="ls-button ls-button--ghost ls-button--sm"
                        type="button"
                        onClick={() => void onDeleteOverride(o.id)}
                      >
                        {strings.forecast.remove}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {forecasts.some((f) => f.is_override) ? (
          <p className="ls-field-hint ls-mt-2">{strings.forecast.overrideNote}</p>
        ) : null}
      </section>
    </div>
  );
}
