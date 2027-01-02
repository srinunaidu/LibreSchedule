// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useMemo, useState } from "react";
import { insightsApi, type AlertFeed, type AlertKind, type AlertRule, type InsightOverview } from "../api/insights";
import { notificationsApi } from "../api/notifications";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

type Site = { id: number; name: string; code?: string };
type Team = { id: number; name: string; site_id: number };

const KINDS: AlertKind[] = [
  "coverage_below",
  "forecast_wmape_above",
  "overtime_above",
  "fairness_spread_above",
  "open_shifts_above",
];

function pad(n: number): string {
  return String(n).padStart(2, "0");
}
function isoDay(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function daysFromToday(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return isoDay(d);
}
function num(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v !== "" && !Number.isNaN(Number(v))) return Number(v);
  return null;
}
function fmt(v: unknown, digits = 2): string {
  const n = num(v);
  if (n === null) return strings.insights.notAvailable;
  return Number.isInteger(n) ? String(n) : n.toFixed(digits);
}
function problemText(p: any, fallback: string): string {
  if (!p) return fallback;
  return p.detail || p.message || p.title || fallback;
}
function kindLabel(kind: string): string {
  switch (kind) {
    case "coverage_below":
      return strings.insights.kindCoverageBelow;
    case "forecast_wmape_above":
      return strings.insights.kindForecastWmapeAbove;
    case "overtime_above":
      return strings.insights.kindOvertimeAbove;
    case "fairness_spread_above":
      return strings.insights.kindFairnessSpreadAbove;
    case "open_shifts_above":
      return strings.insights.kindOpenShiftsAbove;
    default:
      return kind;
  }
}
function directionLabel(direction: unknown): string {
  if (direction === "up") return strings.insights.trendUp;
  if (direction === "down") return strings.insights.trendDown;
  return strings.insights.trendFlat;
}
function forecastDirectionLabel(direction: unknown): string {
  if (direction === "up") return strings.insights.worsening;
  if (direction === "down") return strings.insights.improving;
  return strings.insights.stable;
}

function DemandSparkline({ series }: { series: Array<{ date: string; required_headcount: number }> }) {
  if (series.length < 2) return <p className="ls-muted">{strings.insights.notAvailable}</p>;
  const values = series.map((p) => p.required_headcount);
  const max = Math.max(1, ...values);
  const w = 420;
  const h = 80;
  const step = w / (values.length - 1);
  const points = values
    .map((v, i) => `${(i * step).toFixed(1)},${(h - 6 - (v / max) * (h - 12)).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={strings.insights.demandSeriesTitle} style={{ width: "100%", maxWidth: 520, height: 90 }}>
      <polyline fill="none" stroke="currentColor" strokeWidth="2" points={points} />
    </svg>
  );
}

export function InsightsPage() {
  const { user } = useAuth();
  const role = user?.role_code ?? "ess";
  const canConfigure = role === "admin" || role === "analyst";
  const S = strings.insights;
  const [sites, setSites] = useState<Site[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [siteId, setSiteId] = useState<number | "">("");
  const [teamId, setTeamId] = useState<number | "">("");
  const [dateFrom, setDateFrom] = useState(daysFromToday(-27));
  const [dateTo, setDateTo] = useState(daysFromToday(28));
  const [overview, setOverview] = useState<InsightOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [feed, setFeed] = useState<AlertFeed | null>(null);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [evaluating, setEvaluating] = useState(false);

  const [newKind, setNewKind] = useState<AlertKind>("forecast_wmape_above");
  const [newScopeSite, setNewScopeSite] = useState<number | "">("");
  const [newScopeTeam, setNewScopeTeam] = useState<number | "">("");
  const [newThreshold, setNewThreshold] = useState("10");
  const [newEnabled, setNewEnabled] = useState(true);

  useEffect(() => {
    void (async () => {
      const [sitesRes, teamsRes] = await Promise.all([
        fetch("/api/v1/org/sites?limit=100&offset=0", { credentials: "same-origin" }),
        fetch("/api/v1/org/teams?limit=200&offset=0", { credentials: "same-origin" }),
      ]);
      try {
        if (sitesRes.ok) setSites(((await sitesRes.json())?.items ?? []) as Site[]);
        if (teamsRes.ok) setTeams(((await teamsRes.json())?.items ?? []) as Team[]);
      } catch {
        // Org lists are optional for rendering insights.
      }
    })();
  }, []);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await insightsApi.overview({
        date_from: dateFrom,
        date_to: dateTo,
        site_id: siteId === "" ? undefined : Number(siteId),
        team_id: teamId === "" ? undefined : Number(teamId),
      });
      if (res.ok) setOverview(res.data);
      else setError(problemText(res.error, S.loadError));
    } catch {
      setError(S.loadError);
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, siteId, teamId, S.loadError]);

  const loadRules = useCallback(async () => {
    try {
      const res = await insightsApi.rules();
      if (res.ok) {
        setRules(res.data.items ?? []);
        setRulesError(null);
      } else {
        setRulesError(problemText(res.error, S.rulesLoadError));
      }
    } catch {
      setRulesError(S.rulesLoadError);
    }
  }, [S.rulesLoadError]);

  const loadFeed = useCallback(async () => {
    try {
      const res = await insightsApi.alerts();
      if (res.ok) {
        setFeed(res.data);
        setFeedError(null);
      } else {
        setFeedError(problemText(res.error, S.loadError));
      }
    } catch {
      setFeedError(S.loadError);
    }
  }, [S.loadError]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);
  useEffect(() => {
    void loadRules();
    void loadFeed();
  }, [loadRules, loadFeed]);

  const filteredTeams = useMemo(
    () => teams.filter((t) => (siteId === "" ? true : t.site_id === Number(siteId))),
    [teams, siteId],
  );

  function onApply(e: React.FormEvent) {
    e.preventDefault();
    void loadOverview();
    void loadRules();
    void loadFeed();
  }

  async function onCreateRule(e: React.FormEvent) {
    e.preventDefault();
    if (!canConfigure) return;
    setBusy(true);
    setNotice(null);
    setRulesError(null);
    const threshold = Number(newThreshold);
    if (!Number.isFinite(threshold)) {
      setRulesError(S.ruleError);
      setBusy(false);
      return;
    }
    const scope: { site_id?: number; team_id?: number } = {};
    if (newScopeSite !== "") scope.site_id = Number(newScopeSite);
    if (newScopeTeam !== "") scope.team_id = Number(newScopeTeam);
    try {
      const res = await insightsApi.createRule({
        kind: newKind,
        scope,
        threshold,
        enabled: newEnabled,
      });
      if (res.ok) {
        setNotice(S.ruleCreated);
        await loadRules();
      } else {
        setRulesError(problemText(res.error, S.ruleError));
      }
    } catch {
      setRulesError(S.ruleError);
    } finally {
      setBusy(false);
    }
  }

  async function onToggleRule(rule: AlertRule) {
    if (!canConfigure) return;
    setNotice(null);
    setRulesError(null);
    try {
      const res = await insightsApi.updateRule(rule.id, { enabled: !rule.enabled });
      if (res.ok) {
        setNotice(S.ruleUpdated);
        await loadRules();
      } else {
        setRulesError(problemText(res.error, S.ruleError));
      }
    } catch {
      setRulesError(S.ruleError);
    }
  }

  async function onDeleteRule(rule: AlertRule) {
    if (!canConfigure) return;
    setNotice(null);
    setRulesError(null);
    try {
      const res = await insightsApi.deleteRule(rule.id);
      if (res.ok) {
        setNotice(S.ruleDeleted);
        await loadRules();
      } else {
        setRulesError(problemText(res.error, S.ruleError));
      }
    } catch {
      setRulesError(S.ruleError);
    }
  }

  async function onEvaluate() {
    if (!canConfigure) return;
    setEvaluating(true);
    setNotice(null);
    setRulesError(null);
    try {
      const res = await insightsApi.evaluate({ date_from: dateFrom, date_to: dateTo });
      if (res.ok) {
        setNotice(S.evaluated);
        window.setTimeout(() => void loadFeed(), 500);
      } else {
        setRulesError(problemText(res.error, S.evaluateError));
      }
    } catch {
      setRulesError(S.evaluateError);
    } finally {
      setEvaluating(false);
    }
  }

  async function onMarkRead(id: number) {
    try {
      const res = await notificationsApi.markRead(id);
      if (res.ok) await loadFeed();
    } catch {
      // Best effort; feed can be refreshed manually.
    }
  }

  function scopeLabel(rule: AlertRule): string {
    const ids: string[] = [];
    if (rule.scope.site_id) {
      const site = sites.find((s) => s.id === rule.scope.site_id);
      ids.push(site?.name ?? `#${rule.scope.site_id}`);
    }
    if (rule.scope.team_id) {
      const team = teams.find((t) => t.id === rule.scope.team_id);
      ids.push(team?.name ?? `#${rule.scope.team_id}`);
    }
    return ids.length ? ids.join(" · ") : S.allSites;
  }

  const fc = overview?.forecast_accuracy;
  const dem = overview?.demand_variability;
  const fair = overview?.fairness;

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={S.title}
        description={S.subtitle}
        actions={<button type="button" className="ls-button ls-button--secondary" onClick={() => { void loadOverview(); void loadRules(); void loadFeed(); }}>{S.refresh}</button>}
      />
      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}

      <section className="ls-panel">
        <form className="ls-flex-row" onSubmit={onApply} style={{ alignItems: "end" }}>
          <label className="ls-field">
            <span className="ls-label">{S.siteId}</span>
            <select className="ls-select" value={siteId} onChange={(e) => { setSiteId(e.target.value ? Number(e.target.value) : ""); setTeamId(""); }}>
              <option value="">{S.allSites}</option>
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-label">{S.teamId}</span>
            <select className="ls-select" value={teamId} onChange={(e) => setTeamId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">{S.allTeams}</option>
              {filteredTeams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-label">{S.dateFrom}</span>
            <input className="ls-input" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </label>
          <label className="ls-field">
            <span className="ls-label">{S.dateTo}</span>
            <input className="ls-input" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </label>
          <button type="submit" className="ls-button ls-button--primary" disabled={loading}>{S.apply}</button>
        </form>
      </section>

      {loading && !overview ? <LoadingState label={S.loading} rows={4} /> : null}

      {fc && dem && fair ? (
        <>
          <section className="ls-panel">
            <h3 className="ls-panel__title">{S.forecastTitle}</h3>
            <dl className="ls-detail-grid">
              <div><dt>{S.evaluations}</dt><dd>{fc.evaluations}</dd></div>
              <div><dt>{S.mae}</dt><dd>{fmt(fc.mae)}</dd></div>
              <div><dt>{S.wmape}</dt><dd>{fmt(fc.wmape)}</dd></div>
              <div><dt>{S.bias}</dt><dd>{fmt(fc.bias)}</dd></div>
              <div><dt>{S.forecastTrend}</dt><dd>{fc.wmape_trend ? `${forecastDirectionLabel(fc.wmape_trend.direction)} (${fmt(fc.wmape_trend.change)})` : S.notAvailable}</dd></div>
            </dl>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{S.demandTitle}</h3>
            <dl className="ls-detail-grid">
              <div><dt>{S.mean}</dt><dd>{fmt(dem.mean)}</dd></div>
              <div><dt>{S.stddev}</dt><dd>{fmt(dem.stddev)}</dd></div>
              <div><dt>{S.cv}</dt><dd>{fmt(dem.cv)}</dd></div>
              <div><dt>{S.trendSlope}</dt><dd>{fmt(dem.trend_slope)}</dd></div>
              <div><dt>{S.direction}</dt><dd>{directionLabel(dem.trend_direction)}</dd></div>
              <div><dt>{S.changePct}</dt><dd>{fmt(dem.change_pct)}</dd></div>
            </dl>
            <div className="ls-mt-2"><DemandSparkline series={dem.series} /></div>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{S.fairnessTitle}</h3>
            <dl className="ls-detail-grid">
              <div><dt>{S.employees}</dt><dd>{fair.employees}</dd></div>
              <div><dt>{S.hoursSpread}</dt><dd>{fmt(fair.hours_spread)}</dd></div>
              <div><dt>{S.weekendSpread}</dt><dd>{fmt(fair.weekend_shift_spread)}</dd></div>
              <div><dt>{S.nightSpread}</dt><dd>{fmt(fair.night_shift_spread)}</dd></div>
              <div><dt>{S.overtimeSpread}</dt><dd>{fmt(fair.overtime_hours_spread)}</dd></div>
              <div><dt>{S.solverRuns}</dt><dd>{fair.solver.runs}</dd></div>
              <div><dt>{S.solverStability}</dt><dd>{fmt(fair.solver.stability_pct)}</dd></div>
            </dl>
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{S.trendsTitle}</h3>
            {overview?.trends.length ? (
              <div className="ls-table-wrap">
                <table className="ls-table">
                  <thead><tr><th>{S.metric}</th><th>{S.direction}</th><th>{S.value}</th></tr></thead>
                  <tbody>
                    {overview.trends.map((t) => (
                      <tr key={String(t.metric)}>
                        <td>{String(t.metric)}</td>
                        <td>{directionLabel(t.direction)}</td>
                        <td>{fmt(t.change_pct ?? t.change ?? t.trend_slope)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState message={S.loadError} />}
          </section>

          <section className="ls-panel">
            <h3 className="ls-panel__title">{S.breakdownTitle}</h3>
            <div className="ls-table-wrap">
              <table className="ls-table">
                <thead>
                  <tr>
                    <th>{S.siteId}</th>
                    <th>{S.wmape}</th>
                    <th>{S.mean}</th>
                    <th>{S.stddev}</th>
                    <th>{S.hoursSpread}</th>
                  </tr>
                </thead>
                <tbody>
                  {fc.by_site.map((row) => {
                    const demandRow = dem.by_site.find((d) => d.site_id === row.site_id);
                    const fairRow = fair.by_site.find((f) => f.site_id === row.site_id);
                    return (
                      <tr key={String(row.site_id)}>
                        <td>{String(row.site_name ?? row.site_id)}</td>
                        <td>{fmt(row.wmape)}</td>
                        <td>{fmt(demandRow?.mean)}</td>
                        <td>{fmt(demandRow?.stddev)}</td>
                        <td>{fmt(fairRow?.hours_spread)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : null}

      <section className="ls-panel">
        <div className="ls-flex-between ls-mb-2">
          <div>
            <h3 className="ls-panel__title">{S.rulesTitle}</h3>
            <p className="ls-muted" style={{ margin: 0 }}>{S.rulesSubtitle}</p>
          </div>
          {canConfigure ? (
            <button type="button" className="ls-button ls-button--secondary ls-button--sm" disabled={evaluating} onClick={() => void onEvaluate()}>
              {evaluating ? S.evaluating : S.evaluateNow}
            </button>
          ) : null}
        </div>
        {!canConfigure ? <p className="ls-muted">{S.rulesReadOnly}</p> : null}
        {rulesError ? <Alert kind="error">{rulesError}</Alert> : null}
        {canConfigure ? (
          <form className="ls-form-grid" onSubmit={onCreateRule}>
            <label className="ls-field">
              {S.kind}
              <select className="ls-select" value={newKind} onChange={(e) => setNewKind(e.target.value as AlertKind)}>
                {KINDS.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
              </select>
            </label>
            <label className="ls-field">
              {S.scopeSite}
              <select className="ls-select" value={newScopeSite} onChange={(e) => { setNewScopeSite(e.target.value ? Number(e.target.value) : ""); setNewScopeTeam(""); }}>
                <option value="">{S.allSites}</option>
                {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </label>
            <label className="ls-field">
              {S.scopeTeam}
              <select className="ls-select" value={newScopeTeam} onChange={(e) => setNewScopeTeam(e.target.value ? Number(e.target.value) : "")}>
                <option value="">{S.allTeams}</option>
                {teams.filter((t) => newScopeSite === "" || t.site_id === Number(newScopeSite)).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </label>
            <label className="ls-field">
              {S.threshold}
              <input className="ls-input" type="number" step="0.01" min={0} value={newThreshold} onChange={(e) => setNewThreshold(e.target.value)} required />
            </label>
            <label className="ls-check">
              <input type="checkbox" checked={newEnabled} onChange={(e) => setNewEnabled(e.target.checked)} /> {S.enabled}
            </label>
            <div className="ls-form-actions">
              <button type="submit" className="ls-button ls-button--primary" disabled={busy}>{busy ? S.saving : S.saveRule}</button>
            </div>
          </form>
        ) : null}
        {rules.length === 0 ? <EmptyState message={S.noRules} /> : (
          <div className="ls-table-wrap ls-mt-2">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{S.kind}</th>
                  <th>{S.scope}</th>
                  <th>{S.threshold}</th>
                  <th>{S.enabled}</th>
                  <th>{strings.reports.colActions}</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((rule) => (
                  <tr key={rule.id}>
                    <td>{kindLabel(rule.kind)}</td>
                    <td>{scopeLabel(rule)}</td>
                    <td>{fmt(rule.threshold)}</td>
                    <td>{rule.enabled ? strings.automation.yes : strings.automation.no}</td>
                    <td>
                      {canConfigure ? (
                        <div className="ls-row-actions">
                          <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => void onToggleRule(rule)}>
                            {rule.enabled ? S.disable : S.enable}
                          </button>
                          <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => void onDeleteRule(rule)}>
                            {S.delete}
                          </button>
                        </div>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{S.feedTitle}</h3>
        {feedError ? <Alert kind="error">{feedError}</Alert> : null}
        {!feed || feed.items.length === 0 ? <EmptyState message={S.noAlerts} /> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{S.colAlert}</th><th>{S.colDetails}</th><th>{S.colStatus}</th><th>{strings.reports.colCreated}</th><th>{strings.reports.colActions}</th></tr></thead>
              <tbody>
                {feed.items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.title ?? S.feedTitle}</td>
                    <td>{item.body ?? ""}</td>
                    <td>{item.read_at ? "" : S.unread}</td>
                    <td>{item.created_at ? String(item.created_at).replace("T", " ").slice(0, 19) : ""}</td>
                    <td>
                      {item.read_at ? null : (
                        <button type="button" className="ls-button ls-button--secondary ls-button--sm" onClick={() => void onMarkRead(item.id)}>
                          {S.markRead}
                        </button>
                      )}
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
