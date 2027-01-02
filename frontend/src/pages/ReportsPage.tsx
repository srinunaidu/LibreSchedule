// SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useState } from "react";

import {
  reportsApi,
  type AnalyticsOverview,
  type AnalyticsSiteRow,
  type ReportKind,
  type ReportResponse,
  type ReportRun,
} from "../api/reports";
import { jobSchedulesApi, type JobSchedule } from "../api/jobSchedules";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router";
import { strings } from "../i18n/strings";

function problemText(p: { detail?: string | null; title?: string; message?: string } | null | undefined): string {
  if (!p) return "";
  return p.detail || p.message || p.title || "";
}

type Site = { id: number; name: string; code?: string };
type Team = { id: number; name: string; site_id: number };

const TABS: { kind: ReportKind; label: string }[] = [
  { kind: "coverage", label: strings.reports.tabCoverage },
  { kind: "fill-rate", label: strings.reports.tabFillRate },
  { kind: "absences", label: strings.reports.tabAbsences },
  { kind: "hours", label: strings.reports.tabHours },
  { kind: "scheduled-vs-actual", label: strings.reports.tabScheduledVsActual },
];

function todayIso(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function daysAgoIso(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() - n);
  const pad = (x: number) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function num(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v !== "" && !Number.isNaN(Number(v))) return Number(v);
  return null;
}

function fmtPct(v: unknown): string {
  if (v === "not_available" || v === null || v === undefined) return strings.reports.notAvailable;
  const n = num(v);
  if (n === null) return String(v);
  return `${n.toFixed(2)}%`;
}

function fmtNum(v: unknown): string {
  if (v === null || v === undefined) return "—";
  const n = num(v);
  if (n === null) return String(v);
  return Number.isInteger(n) ? String(n) : n.toFixed(2);
}

function SimpleBars({ values, labels }: { values: number[]; labels: string[] }) {
  const max = Math.max(1, ...values.map((v) => (Number.isFinite(v) ? v : 0)));
  const w = 640;
  const h = 160;
  const pad = 24;
  const bw = values.length > 0 ? (w - pad * 2) / values.length : 10;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={strings.reports.chartLabel} style={{ width: "100%", maxWidth: 720, height: 180 }}>
      <line x1={pad} y1={h - pad} x2={w - pad} y2={h - pad} stroke="currentColor" strokeOpacity="0.25" />
      {values.map((v, i) => {
        const val = Number.isFinite(v) ? v : 0;
        const bh = ((h - pad * 2) * val) / max;
        const x = pad + i * bw + 4;
        const y = h - pad - bh;
        return (
          <g key={i}>
            <rect x={x} y={y} width={Math.max(2, bw - 8)} height={Math.max(0, bh)} fill="currentColor" opacity="0.35" rx="2" />
            {values.length <= 14 ? (
              <text x={x + Math.max(2, bw - 8) / 2} y={h - 6} fontSize="8" textAnchor="middle" fill="currentColor" opacity="0.7">
                {labels[i] ?? ""}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

export function ReportsPage() {
  const [tab, setTab] = useState<ReportKind>("coverage");
  const [sites, setSites] = useState<Site[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [siteId, setSiteId] = useState<number | "">("");
  const [teamId, setTeamId] = useState<number | "">("");
  const [dateFrom, setDateFrom] = useState(daysAgoIso(13));
  const [dateTo, setDateTo] = useState(todayIso());
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportFormat, setExportFormat] = useState<"csv" | "xlsx">("csv");
  const [analytics, setAnalytics] = useState<AnalyticsOverview | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [runs, setRuns] = useState<ReportRun[]>([]);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [schedules, setSchedules] = useState<JobSchedule[]>([]);
  const [schedError, setSchedError] = useState<string | null>(null);
  const [runNowBusy, setRunNowBusy] = useState<number | null>(null);
  const [creatingSchedule, setCreatingSchedule] = useState(false);
  const [schedName, setSchedName] = useState("");
  const [schedCron, setSchedCron] = useState("0 6 * * 1");
  const [schedTz, setSchedTz] = useState("UTC");
  const [schedType, setSchedType] = useState<"cron" | "interval">("cron");
  const [schedInterval, setSchedInterval] = useState(60);
  const [schedEnabled, setSchedEnabled] = useState(true);

  useEffect(() => {
    void (async () => {
      const [sitesRes, teamsRes] = await Promise.all([
        fetch("/api/v1/org/sites?limit=100&offset=0", { credentials: "same-origin" }),
        fetch("/api/v1/org/teams?limit=200&offset=0", { credentials: "same-origin" }),
      ]);
      if (sitesRes.ok) {
        const data = await sitesRes.json();
        const items = (data?.items ?? []) as Site[];
        setSites(items);
        if (items.length > 0) setSiteId((prev) => prev || items[0].id);
      }
      if (teamsRes.ok) {
        const data = await teamsRes.json();
        setTeams((data?.items ?? []) as Team[]);
      }
    })();
  }, []);

  const filteredTeams = useMemo(() => teams.filter((t) => (siteId ? t.site_id === siteId : true)), [teams, siteId]);

  async function loadAnalytics() {
    if (typeof reportsApi.analyticsOverview !== "function") return;
    setAnalyticsLoading(true);
    try {
      const res = await reportsApi.analyticsOverview(dateFrom, dateTo);
      if (res.ok) {
        setAnalytics(res.data);
        setAnalyticsError(null);
      } else {
        setAnalyticsError(problemText(res.error) || strings.reports.error);
      }
    } catch {
      setAnalyticsError(strings.reports.error);
    } finally {
      setAnalyticsLoading(false);
    }
  }

  async function loadRuns() {
    const res = await reportsApi.listRuns(20, 0);
    if (res.ok) { setRuns(res.data.items ?? []); setRunsError(null); }
    else setRunsError(problemText(res.error) || strings.reports.error);
  }
  async function loadSchedules() {
    const res = await jobSchedulesApi.list(100, 0);
    if (res.ok) {
      const items = (res.data.items ?? []).filter((s) => s.kind === "reports.export");
      setSchedules(items);
      setSchedError(null);
    } else {
      // Analyst may be read-only; 403 is possible if no permission - show soft error
      setSchedError(problemText(res.error) || "");
    }
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void loadRuns(); void loadSchedules(); void loadAnalytics(); }, []);

  async function onRunExportJob() {
    if (!siteId) return;
    setExporting(true);
    setError(null);
    try {
      const res = await reportsApi.enqueueRun(
        tab,
        {
          site_id: Number(siteId),
          team_id: teamId === "" ? undefined : Number(teamId),
          date_from: dateFrom,
          date_to: dateTo,
        },
        exportFormat,
      );
      if (!res.ok) setError(problemText(res.error) || strings.reports.error);
      else await loadRuns();
    } finally {
      setExporting(false);
    }
  }

  async function onCreateSchedule(e: React.FormEvent) {
    e.preventDefault();
    if (!siteId || !schedName.trim()) return;
    setCreatingSchedule(true);
    setSchedError(null);
    const payload: Record<string, unknown> = {
      kind: tab,
      site_id: Number(siteId),
      team_id: teamId === "" ? undefined : Number(teamId),
      date_from: dateFrom,
      date_to: dateTo,
      format: exportFormat,
    };
    const res = await jobSchedulesApi.create({
      name: schedName.trim(),
      kind: "reports.export",
      schedule_type: schedType,
      cron_expr: schedType === "cron" ? schedCron : null,
      interval_minutes: schedType === "interval" ? Number(schedInterval) : null,
      timezone: schedTz || "UTC",
      payload,
      enabled: schedEnabled,
      misfire_policy: "skip",
    });
    setCreatingSchedule(false);
    if (res.ok) { setSchedName(""); await loadSchedules(); }
    else setSchedError(problemText(res.error) || strings.reports.error);
  }

  async function onRunScheduleNow(id: number) {
    setRunNowBusy(id);
    const res = await jobSchedulesApi.runNow(id);
    setRunNowBusy(null);
    if (!res.ok) setSchedError(problemText(res.error) || strings.reports.error);
    else { await loadSchedules(); await loadRuns(); }
  }

  async function onToggleSchedule(s: JobSchedule) {
    const res = await jobSchedulesApi.update(s.id, { enabled: !s.enabled });
    if (!res.ok) setSchedError(problemText(res.error) || strings.reports.error);
    else await loadSchedules();
  }

  async function onDeleteSchedule(id: number) {
    const res = await jobSchedulesApi.remove(id);
    if (!res.ok) setSchedError(problemText(res.error) || strings.reports.error);
    else await loadSchedules();
  }

  async function load(nextPage = page, nextTab = tab) {
    if (!siteId || !dateFrom || !dateTo) return;
    setLoading(true);
    setError(null);
    setForbidden(false);
    const res = await reportsApi.get(nextTab, {
      site_id: Number(siteId),
      team_id: teamId === "" ? undefined : Number(teamId),
      date_from: dateFrom,
      date_to: dateTo,
      page: nextPage,
      page_size: 50,
    });
    setLoading(false);
    if (res.ok) {
      setReport(res.data);
    } else {
      if (res.error.status === 403) setForbidden(true);
      setError(problemText(res.error) || strings.reports.error);
      setReport(null);
    }
  }

  useEffect(() => {
    if (siteId) void load(1, tab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, siteId]);

  function onApply(e: React.FormEvent) {
    e.preventDefault();
    setPage(1);
    void load(1, tab);
    void loadAnalytics();
  }

  async function onExport() {
    if (!siteId) return;
    setExporting(true);
    setError(null);
    try {
      await reportsApi.exportCsv(
        tab,
        {
          site_id: Number(siteId),
          team_id: teamId === "" ? undefined : Number(teamId),
          date_from: dateFrom,
          date_to: dateTo,
        },
        exportFormat,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : strings.reports.error);
    } finally {
      setExporting(false);
    }
  }

  const summaryTiles = useMemo(() => {
    const s = (report?.summary ?? {}) as Record<string, unknown>;
    if (tab === "coverage") {
      return [
        { label: strings.reports.colRequired, value: fmtNum(s.required_headcount) },
        { label: strings.reports.colAssigned, value: fmtNum(s.assigned_headcount) },
        { label: strings.reports.colOpenShifts, value: fmtNum(s.open_shift_count) },
        { label: strings.reports.colCoveragePct, value: fmtPct(s.coverage_pct) },
      ];
    }
    if (tab === "fill-rate") {
      return [
        { label: strings.reports.colFilled, value: fmtNum(s.filled_shifts) },
        { label: strings.reports.colTotalShifts, value: fmtNum(s.total_shifts) },
        { label: strings.reports.colOpenShifts, value: fmtNum(s.open_shift_count) },
        { label: strings.reports.colFillRatePct, value: fmtPct(s.fill_rate_pct) },
      ];
    }
    if (tab === "absences") {
      return [
        { label: strings.reports.summaryAbsences, value: fmtNum(s.absence_count) },
        { label: strings.reports.summaryAbsenceDays, value: fmtNum(s.absence_days_total) },
        { label: strings.reports.summaryEmployees, value: fmtNum(s.unique_employees) },
      ];
    }
    if (tab === "hours") {
      return [
        { label: strings.reports.colScheduledHours, value: fmtNum(s.scheduled_hours) },
        { label: strings.reports.colOvertimeHours, value: fmtNum(s.overtime_hours) },
        { label: strings.reports.summaryEmployees, value: fmtNum(s.employee_count) },
      ];
    }
    return [
      { label: strings.reports.summaryScheduledRows, value: fmtNum(s.scheduled_rows) },
      { label: strings.reports.summaryAsScheduled, value: fmtNum(s.as_scheduled_count) },
      { label: strings.reports.summaryAbsentTimeOff, value: fmtNum(s.absent_time_off_count) },
      { label: strings.reports.summaryMissedDueToAbsence, value: fmtNum(s.missed_due_to_approved_absence_count) },
    ];
  }, [report, tab]);

  const chart = useMemo(() => {
    const items = (report?.items ?? []) as Record<string, unknown>[];
    if (tab === "coverage") {
      return {
        labels: items.map((r) => String(r.date ?? "").slice(5)),
        values: items.map((r) => (r.coverage_pct === "not_available" ? 0 : num(r.coverage_pct) ?? 0)),
      };
    }
    if (tab === "fill-rate") {
      return { labels: items.map((r) => String(r.date ?? "").slice(5)), values: items.map((r) => (r.fill_rate_pct === "not_available" ? 0 : num(r.fill_rate_pct) ?? 0)) };
    }
    if (tab === "absences") {
      return { labels: items.map((r) => String(r.date ?? "").slice(5)), values: items.map((r) => num(r.absence_value) ?? 0) };
    }
    if (tab === "hours") {
      return { labels: items.map((r) => String(r.employee_name ?? "").slice(0, 6)), values: items.map((r) => num(r.scheduled_hours) ?? 0) };
    }
    return { labels: items.map((r) => String(r.date ?? "").slice(5)), values: items.map((r) => (r.actual === "as_scheduled" ? 1 : 0)) };
  }, [report, tab]);

  const items = (report?.items ?? []) as Record<string, unknown>[];

  function renderTable() {
    if (loading) return <LoadingState label={strings.reports.loading} />;
    if (forbidden) return <Alert kind="error">{strings.reports.forbidden}</Alert>;
    if (!report) return null;
    if (items.length === 0) return <EmptyState message={strings.reports.empty} />;

    const header = (cols: string[]) => (
      <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
    );

    if (tab === "coverage") {
      return (
        <div className="ls-table-wrap">
          <table className="ls-table">
            {header([strings.reports.colDate, strings.reports.colRequired, strings.reports.colAssigned, strings.reports.colOpenShifts, strings.reports.colCoveragePct])}
            <tbody>
              {items.map((r, i) => (
                <tr key={i}>
                  <td>{String(r.date ?? "")}</td>
                  <td>{r.required_headcount === null ? strings.reports.notAvailable : fmtNum(r.required_headcount)}</td>
                  <td>{fmtNum(r.assigned_headcount)}</td>
                  <td>{fmtNum(r.open_shift_count)}</td>
                  <td>{fmtPct(r.coverage_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    if (tab === "fill-rate") {
      return (
        <div className="ls-table-wrap">
          <table className="ls-table">
            {header([strings.reports.colDate, strings.reports.colFilled, strings.reports.colTotalShifts, strings.reports.colOpenShifts, strings.reports.colFillRatePct])}
            <tbody>
              {items.map((r, i) => (
                <tr key={i}>
                  <td>{String(r.date ?? "")}</td>
                  <td>{fmtNum(r.filled_shifts)}</td>
                  <td>{fmtNum(r.total_shifts)}</td>
                  <td>{fmtNum(r.open_shift_count)}</td>
                  <td>{fmtPct(r.fill_rate_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    if (tab === "absences") {
      return (
        <div className="ls-table-wrap">
          <table className="ls-table">
            {header([strings.reports.colDate, strings.reports.colEmployee, strings.reports.colTeam, strings.reports.colType, strings.reports.colPartial])}
            <tbody>
              {items.map((r, i) => (
                <tr key={i}>
                  <td>{String(r.date ?? "")}</td>
                  <td>{String(r.employee_name ?? "")}</td>
                  <td>{String(r.team_name ?? "—")}</td>
                  <td>{String(r.time_off_type ?? "")}</td>
                  <td>{String(r.partial_day ?? "")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    if (tab === "hours") {
      return (
        <div className="ls-table-wrap">
          <table className="ls-table">
            {header([strings.reports.colEmployee, strings.reports.colTeam, strings.reports.colScheduledHours, strings.reports.colOvertimeHours])}
            <tbody>
              {items.map((r, i) => (
                <tr key={i}>
                  <td>{String(r.employee_name ?? "")}</td>
                  <td>{String(r.team_name ?? "—")}</td>
                  <td>{fmtNum(r.scheduled_hours)}</td>
                  <td>{fmtNum(r.overtime_hours)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    return (
      <div className="ls-table-wrap">
        <table className="ls-table">
          {header([strings.reports.colDate, strings.reports.colEmployee, strings.reports.colTeam, strings.reports.colScheduled, strings.reports.colActual, strings.reports.colReason])}
          <tbody>
            {items.map((r, i) => (
              <tr key={i}>
                <td>{String(r.date ?? "")}</td>
                <td>{String(r.employee_name ?? "")}</td>
                <td>{String(r.team_name ?? "—")}</td>
                <td>{r.scheduled ? strings.reports.yes : strings.reports.no}</td>
                <td>{String(r.actual ?? "")}</td>
                <td>{String(r.time_off_type ?? "—")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.reports.title} description={strings.reports.subtitle} actions={<Link className="ls-button ls-button--secondary" to="/settings#settings-reports-defaults">{strings.settingsPage.configure}</Link>} />

      <section className="ls-panel">
        <div className="ls-row" style={{ justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <div>
            <h3 className="ls-section-title" style={{ marginBottom: 2 }}>{strings.reports.analyticsTitle}</h3>
            <p className="ls-muted" style={{ margin: 0 }}>{strings.reports.analyticsSubtitle}</p>
          </div>
          <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void loadAnalytics()} disabled={analyticsLoading}>
            {strings.reports.analyticsRefresh}
          </button>
        </div>
        {analyticsLoading && !analytics ? <LoadingState label={strings.reports.analyticsLoading} /> : null}
        {analyticsError ? <Alert kind="error">{analyticsError}</Alert> : null}
        {analytics && analytics.items.length === 0 && !analyticsLoading ? <EmptyState message={strings.reports.analyticsEmpty} /> : null}
        {analytics && analytics.items.length > 0 ? (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{strings.reports.analyticsSite}</th>
                  <th>{strings.reports.analyticsEmployees}</th>
                  <th>{strings.reports.analyticsTeams}</th>
                  <th>{strings.reports.analyticsSchedules}</th>
                  <th>{strings.reports.analyticsAssigned}</th>
                  <th>{strings.reports.analyticsOpen}</th>
                  <th>{strings.reports.analyticsFillRate}</th>
                  <th>{strings.reports.analyticsHours}</th>
                  <th>{strings.reports.analyticsOvertime}</th>
                  <th>{strings.reports.analyticsAbsences}</th>
                </tr>
              </thead>
              <tbody>
                {analytics.items.map((row: AnalyticsSiteRow) => (
                  <tr key={row.site_id}>
                    <td>{row.site_name} <span className="ls-muted">({row.site_code})</span></td>
                    <td>{fmtNum(row.employees)}</td>
                    <td>{fmtNum(row.teams)}</td>
                    <td>{fmtNum(row.published_schedules)}</td>
                    <td>{fmtNum(row.assigned_shifts)}</td>
                    <td>{fmtNum(row.open_shifts)}</td>
                    <td>{fmtPct(row.fill_rate_pct)}</td>
                    <td>{fmtNum(row.scheduled_hours)}</td>
                    <td>{fmtNum(row.overtime_hours)}</td>
                    <td>{fmtNum(row.absence_days)}</td>
                  </tr>
                ))}
                <tr>
                  <td><strong>{strings.reports.analyticsTotals}</strong></td>
                  <td>{fmtNum(analytics.totals.employees)}</td>
                  <td>{fmtNum(analytics.totals.teams)}</td>
                  <td>{fmtNum(analytics.totals.published_schedules)}</td>
                  <td>{fmtNum(analytics.totals.assigned_shifts)}</td>
                  <td>{fmtNum(analytics.totals.open_shifts)}</td>
                  <td>{fmtPct(analytics.totals.fill_rate_pct)}</td>
                  <td>{fmtNum(analytics.totals.scheduled_hours)}</td>
                  <td>{fmtNum(analytics.totals.overtime_hours)}</td>
                  <td>{fmtNum(analytics.totals.absence_days)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <div className="ls-panel">
        <div className="ls-row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          {TABS.map((t) => (
            <button
              key={t.kind}
              type="button"
              className={tab === t.kind ? "ls-btn ls-btn--primary" : "ls-btn ls-btn--secondary"}
              onClick={() => { setTab(t.kind); setPage(1); }}
            >
              {t.label}
            </button>
          ))}
        </div>

        <form className="ls-row" style={{ gap: 12, flexWrap: "wrap", alignItems: "end" }} onSubmit={onApply}>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.siteId}</span>
            <select className="ls-select" value={siteId} onChange={(e) => { setSiteId(e.target.value ? Number(e.target.value) : ""); setTeamId(""); }}>
              <option value="">Select site…</option>
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.teamId}</span>
            <select className="ls-select" value={teamId} onChange={(e) => setTeamId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">{strings.reports.allTeams}</option>
              {filteredTeams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.dateFrom}</span>
            <input className="ls-input" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </label>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.dateTo}</span>
            <input className="ls-input" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </label>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.exportFormat}</span>
            <select className="ls-select" value={exportFormat} onChange={(e) => setExportFormat(e.target.value as "csv" | "xlsx")}>
              <option value="csv">CSV</option>
              <option value="xlsx">XLSX</option>
            </select>
          </label>
          <button type="submit" className="ls-btn ls-btn--primary" disabled={!siteId || loading}>{strings.reports.apply}</button>
          <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void onExport()} disabled={!siteId || exporting}>
            {exporting ? strings.reports.exporting : exportFormat === "xlsx" ? strings.reports.exportXlsx : strings.reports.exportCsv}
          </button>
          <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void onRunExportJob()} disabled={!siteId || exporting}>
            {exporting ? strings.reports.runningExport : strings.reports.runExport}
          </button>
        </form>
      </div>

      {error && !forbidden ? <Alert kind="error">{error}</Alert> : null}

      {tab === "scheduled-vs-actual" ? (
        <Alert kind="info">{strings.reports.actualsNote}</Alert>
      ) : null}

      {report && !loading && !forbidden ? (
        <div className="ls-panel">
          <h3 className="ls-section-title" style={{ marginBottom: 12 }}>{strings.reports.summary}</h3>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: 8, marginBottom: 10 }}>
            {summaryTiles.map((tile) => (
              <div key={tile.label} className="ls-panel" style={{ padding: 8 }}>
                <div className="ls-muted" style={{ fontSize: 11 }}>{tile.label}</div>
                <div style={{ fontSize: 16, fontWeight: 600 }}>{tile.value}</div>
              </div>
            ))}
          </div>
          {chart.values.length > 0 ? <SimpleBars values={chart.values} labels={chart.labels} /> : null}
        </div>
      ) : null}

      <div className="ls-panel">
        {renderTable()}
        {report && report.total > 0 ? (
          <div className="ls-row" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <span className="ls-muted">{report.total} rows</span>
            <div className="ls-row" style={{ gap: 8 }}>
              <button type="button" className="ls-btn ls-btn--secondary" disabled={page <= 1 || loading} onClick={() => { const p = page - 1; setPage(p); void load(p, tab); }}>Prev</button>
              <span className="ls-muted">Page {report.page}</span>
              <button type="button" className="ls-btn ls-btn--secondary" disabled={page * report.page_size >= report.total || loading} onClick={() => { const p = page + 1; setPage(p); void load(p, tab); }}>Next</button>
            </div>
          </div>
        ) : null}
      </div>

      <div className="ls-panel">
        <div className="ls-row" style={{ justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <div>
            <h3 className="ls-section-title">{strings.reports.exportsTitle}</h3>
            <p className="ls-muted" style={{ margin: 0 }}>{strings.reports.exportsSubtitle}</p>
          </div>
          <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void loadRuns()}>{strings.reports.refresh}</button>
        </div>
        {runsError ? <Alert kind="error">{runsError}</Alert> : null}
        {runs.length === 0 ? <EmptyState message={strings.reports.noExports} /> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr>
                <th>{strings.reports.colRunId}</th><th>{strings.reports.colKind}</th><th>{strings.reports.colStatus}</th>
                <th>{strings.reports.colRows}</th><th>{strings.reports.colFile}</th><th>{strings.reports.colCreated}</th><th>{strings.reports.colActions}</th>
              </tr></thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td>{r.id}</td>
                    <td>{r.kind}</td>
                    <td>{r.status}{r.error ? ` — ${r.error}` : ""}</td>
                    <td>{r.row_count ?? "—"}</td>
                    <td>{r.file_name ?? "—"}</td>
                    <td>{r.created_at ? String(r.created_at).replace("T", " ").slice(0, 19) : "—"}</td>
                    <td>
                      <button type="button" className="ls-btn ls-btn--secondary" disabled={r.status !== "succeeded"} onClick={() => void reportsApi.downloadRun(r.id)}>
                        {strings.reports.download}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="ls-panel">
        <div style={{ marginBottom: 8 }}>
          <h3 className="ls-section-title">{strings.reports.scheduleTitle}</h3>
          <p className="ls-muted" style={{ margin: 0 }}>{strings.reports.scheduleSubtitle}</p>
          <p className="ls-muted" style={{ margin: "4px 0 0" }}>{strings.reports.presetHint}</p>
        </div>
        {schedError ? <Alert kind="error">{schedError}</Alert> : null}
        <form className="ls-row" style={{ gap: 8, flexWrap: "wrap", alignItems: "end", marginBottom: 12 }} onSubmit={onCreateSchedule}>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.scheduleName}</span>
            <input className="ls-input" value={schedName} onChange={(e) => setSchedName(e.target.value)} placeholder={strings.reports.scheduleNamePlaceholder} />
          </label>
          <label className="ls-field">
            <span className="ls-label">{strings.reports.scheduleType}</span>
            <select className="ls-select" value={schedType} onChange={(e) => setSchedType(e.target.value as "cron" | "interval")}>
              <option value="cron">{strings.reports.scheduleTypeCron}</option>
              <option value="interval">{strings.reports.scheduleTypeInterval}</option>
            </select>
          </label>
          {schedType === "cron" ? (
            <label className="ls-field">
              <span className="ls-label">{strings.reports.cronExpr}</span>
              <input className="ls-input" value={schedCron} onChange={(e) => setSchedCron(e.target.value)} />
            </label>
          ) : (
            <label className="ls-field">
              <span className="ls-label">{strings.reports.intervalMinutes}</span>
              <input className="ls-input" type="number" min={1} value={schedInterval} onChange={(e) => setSchedInterval(Number(e.target.value))} />
            </label>
          )}
          <label className="ls-field">
            <span className="ls-label">{strings.reports.timezone}</span>
            <input className="ls-input" value={schedTz} onChange={(e) => setSchedTz(e.target.value)} />
          </label>
          <label className="ls-field" style={{ minWidth: 90 }}>
            <span className="ls-label">{strings.reports.enabled}</span>
            <input type="checkbox" checked={schedEnabled} onChange={(e) => setSchedEnabled(e.target.checked)} />
          </label>
          <button type="submit" className="ls-btn ls-btn--primary" disabled={creatingSchedule || !siteId || !schedName.trim()}>
            {strings.reports.createSchedule}
          </button>
        </form>

        {schedules.length === 0 ? <EmptyState message={strings.reports.noSchedules} /> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr>
                <th>{strings.reports.colRunId}</th><th>{strings.reports.scheduleName}</th><th>{strings.reports.colKind}</th>
                <th>{strings.reports.colSchedule}</th><th>{strings.reports.colNextRun}</th><th>{strings.reports.colLastStatus}</th>
                <th>{strings.reports.colLastJob}</th><th>{strings.reports.colActions}</th>
              </tr></thead>
              <tbody>
                {schedules.map((s) => (
                  <tr key={s.id}>
                    <td>{s.id}</td>
                    <td>{s.name}</td>
                    <td>{String(((s.payload as Record<string, unknown>)?.kind) ?? s.kind)}</td>
                    <td>{s.schedule_type === "cron" ? s.cron_expr : `every ${s.interval_minutes}m`} ({s.timezone})</td>
                    <td>{s.next_run_at ? String(s.next_run_at).replace("T", " ").slice(0, 19) : "—"}</td>
                    <td>{s.last_status ?? "—"}</td>
                    <td>{s.last_job_id ?? "—"}</td>
                    <td>
                      <div className="ls-row" style={{ gap: 6, flexWrap: "wrap" }}>
                        <button type="button" className="ls-btn ls-btn--secondary" disabled={runNowBusy === s.id} onClick={() => void onRunScheduleNow(s.id)}>
                          {runNowBusy === s.id ? "…" : strings.reports.runNow}
                        </button>
                        <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void onToggleSchedule(s)}>
                          {s.enabled ? strings.reports.disable : strings.reports.enable}
                        </button>
                        <button type="button" className="ls-btn ls-btn--secondary" onClick={() => void onDeleteSchedule(s.id)}>
                          {strings.reports.delete}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {tab === "scheduled-vs-actual" && report?.definition ? (
        <p className="ls-muted" style={{ fontSize: 11 }}>{String(report.definition)}</p>
      ) : null}
    </div>
  );
}
