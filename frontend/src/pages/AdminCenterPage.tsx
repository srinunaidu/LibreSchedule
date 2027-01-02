// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import {
  adminApi,
  EXPORT_TYPES,
  type AdminJob,
  type AdminOverview,
  type Announcement,
  type DataQuality,
  type RuntimeSettings,
  type AdminSession,
} from "../api/admin";
import { complianceApi, type PermissionMatrix } from "../api/compliance";
import { Alert } from "../components/Alert";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Badge } from "../components/ui";
import { strings } from "../i18n/strings";
import { roleLabel } from "../lib/roles";

export function AdminCenterPage() {
  const s = strings.adminCenter;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [quality, setQuality] = useState<DataQuality | null>(null);
  const [jobs, setJobs] = useState<AdminJob[]>([]);
  const [announcements, setAnnouncements] = useState<Announcement[]>([]);
  const [runtime, setRuntime] = useState<RuntimeSettings | null>(null);
  const [sessions, setSessions] = useState<AdminSession[]>([]);
  const [matrix, setMatrix] = useState<PermissionMatrix | null>(null);
  const [complianceLoading, setComplianceLoading] = useState(true);
  const [complianceError, setComplianceError] = useState<string | null>(null);
  const [complianceNotice, setComplianceNotice] = useState<string | null>(null);
  const [complianceBusy, setComplianceBusy] = useState(false);

  const [annTitle, setAnnTitle] = useState("");
  const [annBody, setAnnBody] = useState("");
  const [annSeverity, setAnnSeverity] = useState("info");
  const [annAudience, setAnnAudience] = useState("");
  const [userId, setUserId] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [ov, dq, jb, an, rt, se] = await Promise.all([
      adminApi.overview(),
      adminApi.dataQuality(),
      adminApi.listJobs(),
      adminApi.listAnnouncements(),
      adminApi.runtime(),
      adminApi.listSessions({ active_only: true }),
    ]);
    if (ov.ok) setOverview(ov.data);
    else setError(ov.error.detail || s.loadError);
    if (dq.ok) setQuality(dq.data);
    if (jb.ok) setJobs(jb.data.items);
    if (an.ok) setAnnouncements(an.data.items);
    if (rt.ok) setRuntime(rt.data);
    if (se.ok) setSessions(se.data.items);
    setLoading(false);
  }, [s.loadError]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await complianceApi.permissionMatrix();
        if (!cancelled) {
          if (res.ok) setMatrix(res.data);
        }
      } catch {
        // Permission matrix is optional on initial render; surfaced on demand.
      } finally {
        if (!cancelled) setComplianceLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  async function downloadCompliancePack() {
    setComplianceBusy(true);
    setComplianceError(null);
    setComplianceNotice(null);
    try {
      await complianceApi.downloadPack();
      setComplianceNotice(s.complianceExported);
    } catch (err) {
      setComplianceError(err instanceof Error ? err.message : s.complianceExportError);
    } finally {
      setComplianceBusy(false);
    }
  }

  async function run(action: () => Promise<{ ok: true } | { ok: false; error: { detail?: string } }>, success?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await action();
      if (res.ok) {
        if (success) setNotice(success);
        await load();
      } else {
        setError(res.error.detail || s.requestFailed);
      }
    } finally {
      setBusy(false);
    }
  }

  async function createAnnouncement() {
    if (!annTitle.trim() || !annBody.trim()) {
      setError(s.requestFailed);
      return;
    }
    await run(
      () =>
        adminApi.createAnnouncement({
          title: annTitle.trim(),
          body: annBody.trim(),
          severity: annSeverity,
          audience_role: annAudience || null,
        }),
      s.saved,
    );
    setAnnTitle("");
    setAnnBody("");
  }

  async function saveRuntime() {
    if (!runtime) return;
    await run(() => adminApi.updateRuntime(runtime), s.runtimeSaved);
  }

  async function userAction(action: "revoke" | "unlock") {
    const id = Number(userId);
    if (!Number.isInteger(id) || id <= 0) {
      setError(s.requestFailed);
      return;
    }
    if (action === "revoke") {
      await run(() => adminApi.revokeUserSessions(id), s.saved);
    } else {
      await run(() => adminApi.unlockUser(id), s.saved);
    }
  }

  if (loading && !overview) {
    return (
      <div className="ls-page-stack">
        <PageHeader title={s.title} description={s.intro} />
        <LoadingState label={s.loading} />
      </div>
    );
  }

  const qualityRows: Array<[string, number | undefined]> = quality
    ? [
        [s.employeesWithoutTeam, quality.employees_without_team],
        [s.employeesWithoutSkills, quality.employees_without_skills],
        [s.employeesWithoutAvailability, quality.employees_without_availability],
        [s.employeesWithoutPattern, quality.employees_without_pattern],
        [s.sitesWithoutTeams, quality.sites_without_teams],
        [s.sitesWithoutShiftBlocks, quality.sites_without_shift_blocks],
        [s.missingDemandDays, quality.missing_demand_days_next_2_weeks],
        [s.staleDraftSchedules, quality.stale_draft_schedules],
        [s.failedJobs, quality.failed_jobs],
      ]
    : [];

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={s.title}
        description={s.intro}
        actions={
          <button className="ls-button ls-button--secondary" type="button" onClick={() => void load()}>
            {s.refresh}
          </button>
        }
      />
      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.overview}</h3>
        {overview ? (
          <dl className="ls-detail-grid">
            <div><dt>{s.activeUsers}</dt><dd>{overview.users_active}</dd></div>
            <div><dt>{s.employees}</dt><dd>{overview.employees}</dd></div>
            <div><dt>{s.sites}</dt><dd>{overview.sites}</dd></div>
            <div><dt>{s.publishedSchedules}</dt><dd>{overview.published_schedules}</dd></div>
            <div><dt>{s.openShifts}</dt><dd>{overview.open_shifts}</dd></div>
            <div><dt>{s.failedJobs}</dt><dd>{overview.failed_jobs}</dd></div>
            <div><dt>{s.queuedJobs}</dt><dd>{overview.queued_jobs}</dd></div>
            <div><dt>{s.runningJobs}</dt><dd>{overview.running_jobs}</dd></div>
            <div><dt>{s.lastBackup}</dt><dd>{overview.last_backup ? String(overview.last_backup.finished_at ?? "") : s.none}</dd></div>
          </dl>
        ) : null}
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.dataQuality}</h3>
        <dl className="ls-detail-grid">
          {qualityRows.map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{value ?? 0}</dd></div>
          ))}
        </dl>
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.jobs}</h3>
        {jobs.length === 0 ? <p className="ls-muted">{s.noJobs}</p> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{s.jobId}</th><th>{s.kind}</th><th>{s.status}</th><th>{s.progress}</th><th>{s.error}</th><th>{s.actions}</th></tr></thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td>{job.id}</td>
                    <td>{job.kind}</td>
                    <td><Badge tone={job.status === "failed" ? "danger" : job.status === "running" ? "info" : "neutral"}>{job.status}</Badge></td>
                    <td>{job.progress_pct}%</td>
                    <td>{job.error || s.none}</td>
                    <td>
                      {job.status === "failed" || job.status === "cancelled" ? (
                        <button className="ls-button ls-button--secondary ls-button--sm" type="button" disabled={busy} onClick={() => void run(() => adminApi.retryJob(job.id), s.saved)}>{s.retry}</button>
                      ) : null}
                      {job.status === "queued" || job.status === "running" ? (
                        <button className="ls-button ls-button--ghost ls-button--sm" type="button" disabled={busy} onClick={() => void run(() => adminApi.cancelJob(job.id), s.saved)}>{s.cancel}</button>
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
        <h3 className="ls-panel__title">{s.announcements}</h3>
        <div className="ls-form-grid">
          <label>{s.announcementTitle}<input value={annTitle} onChange={(e) => setAnnTitle(e.target.value)} /></label>
          <label>{s.announcementBody}<textarea value={annBody} onChange={(e) => setAnnBody(e.target.value)} rows={3} /></label>
          <label>{s.announcementSeverity}
            <select value={annSeverity} onChange={(e) => setAnnSeverity(e.target.value)}>
              <option value="info">{s.severityInfo}</option>
              <option value="warning">{s.severityWarning}</option>
              <option value="critical">{s.severityCritical}</option>
            </select>
          </label>
          <label>{s.announcementAudience}
            <select value={annAudience} onChange={(e) => setAnnAudience(e.target.value)}>
              <option value="">{s.announcementAll}</option>
              {(["admin", "manager", "analyst", "ess"] as const).map((role) => (
                <option key={role} value={role}>{roleLabel(role)}</option>
              ))}
            </select>
          </label>
          <button className="ls-button ls-button--primary" type="button" disabled={busy} onClick={() => void createAnnouncement()}>{s.createAnnouncement}</button>
        </div>
        {announcements.length === 0 ? <p className="ls-muted">{s.noAnnouncements}</p> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{s.announcementTitle}</th><th>{s.announcementBody}</th><th>{s.announcementSeverity}</th><th>{s.announcementAudience}</th><th>{s.actions}</th></tr></thead>
              <tbody>
                {announcements.map((a) => (
                  <tr key={a.id}>
                    <td>{a.title}</td>
                    <td>{a.body}</td>
                    <td>{a.severity}</td>
                    <td>{a.audience_role || s.announcementAll}</td>
                    <td><button className="ls-button ls-button--ghost ls-button--sm" type="button" disabled={busy} onClick={() => void run(() => adminApi.archiveAnnouncement(a.id), s.saved)}>{s.archive}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.runtime}</h3>
        {runtime ? (
          <div className="ls-form-grid">
            <label className="ls-check"><input type="checkbox" checked={runtime.maintenance_mode} onChange={(e) => setRuntime({ ...runtime, maintenance_mode: e.target.checked })} />{s.maintenanceMode}</label>
            <label>{s.maintenanceMessage}<input value={runtime.maintenance_message ?? ""} onChange={(e) => setRuntime({ ...runtime, maintenance_message: e.target.value || null })} /></label>
            <label className="ls-check"><input type="checkbox" checked={runtime.imports_enabled} onChange={(e) => setRuntime({ ...runtime, imports_enabled: e.target.checked })} />{s.importsEnabled}</label>
            <label className="ls-check"><input type="checkbox" checked={runtime.portal_updates_enabled} onChange={(e) => setRuntime({ ...runtime, portal_updates_enabled: e.target.checked })} />{s.portalUpdatesEnabled}</label>
            <label className="ls-check"><input type="checkbox" checked={runtime.swaps_enabled} onChange={(e) => setRuntime({ ...runtime, swaps_enabled: e.target.checked })} />{s.swapsEnabled}</label>
            <label className="ls-check"><input type="checkbox" checked={runtime.reports_export_enabled} onChange={(e) => setRuntime({ ...runtime, reports_export_enabled: e.target.checked })} />{s.reportsExportEnabled}</label>
            <button className="ls-button ls-button--primary" type="button" disabled={busy} onClick={() => void saveRuntime()}>{s.saveRuntime}</button>
          </div>
        ) : null}
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.sessions}</h3>
        <div className="ls-flex-row">
          <label>{s.userId}<input value={userId} onChange={(e) => setUserId(e.target.value)} style={{ width: 100 }} /></label>
          <button className="ls-button ls-button--secondary ls-button--sm" type="button" disabled={busy} onClick={() => void userAction("revoke")}>{s.revokeAllSessions}</button>
          <button className="ls-button ls-button--secondary ls-button--sm" type="button" disabled={busy} onClick={() => void userAction("unlock")}>{s.unlockUser}</button>
        </div>
        {sessions.length === 0 ? <p className="ls-muted">{s.noSessions}</p> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{s.sessionUser}</th><th>{s.sessionRole}</th><th>{s.sessionLastSeen}</th><th>{s.sessionExpires}</th><th>{s.sessionIp}</th><th>{s.actions}</th></tr></thead>
              <tbody>
                {sessions.map((sess) => (
                  <tr key={sess.id}>
                    <td>{sess.user_email}</td>
                    <td>{sess.role_code}</td>
                    <td>{sess.last_seen_at}</td>
                    <td>{sess.expires_at}</td>
                    <td>{sess.ip || s.none}</td>
                    <td><button className="ls-button ls-button--ghost ls-button--sm" type="button" disabled={busy} onClick={() => void run(() => adminApi.revokeSession(sess.id), s.saved)}>{s.revoke}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-flex-between ls-mb-2">
          <div>
            <h3 className="ls-panel__title">{s.complianceTitle}</h3>
            <p className="ls-muted" style={{ margin: "4px 0 0" }}>{s.complianceSubtitle}</p>
          </div>
          <button className="ls-button ls-button--primary ls-button--sm" type="button" disabled={complianceBusy} onClick={() => void downloadCompliancePack()}>
            {complianceBusy ? s.complianceExporting : s.complianceExport}
          </button>
        </div>
        {complianceError ? <Alert kind="error">{complianceError}</Alert> : null}
        {complianceNotice ? <Alert kind="success">{complianceNotice}</Alert> : null}
        <h4>{s.permissionsMatrix}</h4>
        {complianceLoading ? <p className="ls-muted">{s.complianceLoading}</p> : !matrix ? <p className="ls-muted">{s.complianceNoData}</p> : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{s.permission}</th>
                  {matrix.roles.map((role) => <th key={role.code}>{role.name}</th>)}
                </tr>
              </thead>
              <tbody>
                {matrix.permissions.map((cell) => (
                  <tr key={cell.cell}>
                    <td>{cell.cell}</td>
                    {matrix.roles.map((role) => (
                      <td key={role.code}>{cell.roles.includes(role.code) ? "✓" : "—"}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.exports}</h3>
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead><tr><th>{s.kind}</th><th>{s.downloadCsv}</th><th>{s.downloadXlsx}</th></tr></thead>
            <tbody>
              {EXPORT_TYPES.map((type) => (
                <tr key={type}>
                  <td>{type}</td>
                  <td><a className="ls-inline-link" href={adminApi.exportUrl(type, "csv")}>{s.downloadCsv}</a></td>
                  <td><a className="ls-inline-link" href={adminApi.exportUrl(type, "xlsx")}>{s.downloadXlsx}</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
