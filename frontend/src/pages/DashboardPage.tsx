// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { asRoleCode } from "../api";
import { dashboardApi, type DashboardData } from "../api/dashboard";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import {
  IconActivity,
  IconBadge,
  IconCalendar,
  IconChart,
  IconClock,
  IconFile,
  IconMapPin,
  IconShield,
  IconUsers,
} from "../components/icons";
import { LoadingState } from "../components/LoadingState";
import { StatCard } from "../components/ui";
import { strings, t } from "../i18n/strings";

function fmtCount(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return String(value);
  return String(value);
}

function checklistLabel(key: string): string {
  const d = strings.dashboard;
  switch (key) {
    case "sites":
      return d.stepSites;
    case "employees":
      return d.stepEmployees;
    case "skills":
      return d.stepSkills;
    case "shift_templates":
      return d.stepShiftTemplates;
    case "demand":
      return d.stepDemand;
    case "forecast":
      return d.stepForecast;
    case "published_schedule":
      return d.stepPublished;
    default:
      return key;
  }
}

function AdminSections({ data }: { data: DashboardData }) {
  const d = strings.dashboard;
  const counts = data.counts ?? {};
  const update = data.update ?? {};
  const system = data.system ?? {};
  const db = (system.db ?? {}) as Record<string, any>;
  const worker = (system.worker ?? {}) as Record<string, any>;
  const queue = (system.queue ?? {}) as Record<string, any>;
  const lastBackup = (system.last_backup ?? null) as Record<string, any> | null;
  const hasUpdate = Boolean(
    update.status !== "disabled" &&
      update.enabled !== false &&
      update.latest &&
      update.current &&
      String(update.latest) !== String(update.current),
  );
  const dbOk = Boolean(db.reachable) && db.at_head !== false;
  return (
    <>
      {hasUpdate ? (
        <Alert kind="warning">
          <div>
            <strong>{d.updateAvailableTitle}</strong>{" "}
            {d.updateAvailableBody}{" "}
            <Link className="ls-inline-link" to="/system-status">{d.updateStatusCta}</Link>
          </div>
        </Alert>
      ) : null}

      <section className="ls-stats-grid" aria-label={d.overviewLabel}>
        <StatCard label={d.statUsers} value={fmtCount(counts.users)} hint={d.statHintUsers} icon={<IconUsers />} tone="primary" />
        <StatCard label={d.statAssociates} value={fmtCount(counts.employees)} hint={d.statHintAssociates} icon={<IconBadge />} tone="success" />
        <StatCard label={d.statSites} value={fmtCount(counts.sites)} hint={d.statHintSites} icon={<IconMapPin />} tone="primary" />
        <StatCard label={d.statPublished} value={fmtCount(counts.published_schedules)} hint={d.statHintPublished} icon={<IconCalendar />} tone="neutral" />
      </section>

      <div className="grid-2">
        <section className="ls-panel">
          <h3 className="ls-panel__title">{d.onboardingTitle}</h3>
          <p className="ls-panel__desc ls-mb-2">{d.onboardingHint}</p>
          <ul className="ls-action-list">
            {(data.checklist ?? []).map((item) => (
              <li key={item.key} className="ls-flex-between ls-onboarding-item">
                <span>
                  <span aria-hidden="true">{item.done ? "✓" : "○"}</span>{" "}
                  {checklistLabel(item.key)}
                  {item.count > 0 ? <span className="ls-muted"> ({item.count})</span> : null}
                </span>
                <Link className="ls-inline-link" to={item.link}>{d.viewSchedule}</Link>
              </li>
            ))}
          </ul>
        </section>

        <section className="ls-panel">
          <h3 className="ls-panel__title">{d.systemTitle}</h3>
          <dl className="ls-detail-grid">
            <div><dt>{d.systemVersion}</dt><dd>{fmtCount(system.version)}</dd></div>
            <div>
              <dt>{d.systemDatabase}</dt>
              <dd>{dbOk ? d.systemHealthy : d.systemUnavailable} {db.at_head === false ? `· ${d.systemBehind}` : db.at_head === true ? `· ${d.systemAtHead}` : ""}</dd>
            </div>
            <div>
              <dt>{d.systemWorker}</dt>
              <dd>{worker.alive ? d.systemHealthy : d.systemUnavailable}</dd>
            </div>
            <div>
              <dt>{d.systemQueue}</dt>
              <dd>{fmtCount(queue.queued)} / {fmtCount(queue.running)} / {fmtCount(queue.failed)}</dd>
            </div>
            <div>
              <dt>{d.systemBackup}</dt>
              <dd>{lastBackup?.finished_at ? String(lastBackup.finished_at).replace("T", " ").slice(0, 19) : strings.adminCenter.none}</dd>
            </div>
          </dl>
        </section>
      </div>
    </>
  );
}

function OpsSections({ data }: { data: DashboardData }) {
  const d = strings.dashboard;
  const counts = data.counts ?? {};
  const approvals = data.approvals ?? {};
  const shortages = data.shortages ?? {};
  const alerts = data.alerts ?? {};
  const draftList = (data.drafts ?? []) as Array<Record<string, any>>;
  const shortageList = (shortages.schedules ?? []) as Array<Record<string, any>>;
  const alertItems = (alerts.items ?? []) as Array<Record<string, any>>;
  return (
    <>
      <section className="ls-stats-grid" aria-label={d.overviewLabel}>
        <StatCard label={d.analystDraftsTitle} value={fmtCount(counts.drafts)} hint={strings.nav.schedules} icon={<IconFile />} tone="primary" />
        <StatCard label={d.analystApprovalsTitle} value={fmtCount(counts.pending_approvals)} hint={strings.nav.schedules} icon={<IconClock />} tone={Number(counts.pending_approvals ?? 0) > 0 ? "warning" : "neutral"} />
        <StatCard label={d.analystShortagesTitle} value={fmtCount(counts.open_shifts)} hint={strings.nav.schedules} icon={<IconCalendar />} tone={Number(counts.open_shifts ?? 0) > 0 ? "warning" : "neutral"} />
        <StatCard label={d.analystAlertsTitle} value={fmtCount(alerts.unread)} hint={strings.nav.insights} icon={<IconActivity />} tone={Number(alerts.unread ?? 0) > 0 ? "danger" : "neutral"} />
      </section>

      <div className="grid-2">
        <section className="ls-panel">
          <div className="ls-flex-between ls-mb-2">
            <h3 className="ls-panel__title" style={{ marginBottom: 0 }}>{d.analystDraftsTitle}</h3>
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/schedules">{d.quickActionSchedules}</Link>
          </div>
          {draftList.length === 0 ? <p className="ls-muted">{d.analystDraftsEmpty}</p> : (
            <div className="ls-table-wrap">
              <table className="ls-table">
                <thead><tr><th>{strings.nav.schedules}</th><th>{strings.nav.sites}</th></tr></thead>
                <tbody>
                  {draftList.map((item) => (
                    <tr key={String(item.id)}>
                      <td>
                        <Link className="ls-inline-link" to={String(item.link ?? "/schedules")}>
                          {d.viewSchedule}
                        </Link>
                      </td>
                      <td>{t(d.analystDraftMeta, { site: String(item.site_name ?? "—"), week: String(item.week_start ?? ""), version: String(item.version ?? "") })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="ls-panel">
          <div className="ls-flex-between ls-mb-2">
            <h3 className="ls-panel__title" style={{ marginBottom: 0 }}>{d.analystApprovalsTitle}</h3>
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/approvals">{d.analystApprovalsCta}</Link>
          </div>
          <dl className="ls-detail-grid">
            <div><dt>{d.analystApprovalsTimeOff}</dt><dd>{fmtCount(approvals.time_off)}</dd></div>
            <div><dt>{d.analystApprovalsSwaps}</dt><dd>{fmtCount(approvals.swaps)}</dd></div>
            <div><dt>{d.analystApprovalsChanges}</dt><dd>{fmtCount(approvals.change_requests)}</dd></div>
            <div><dt>{d.analystApprovalsSchedules}</dt><dd>{fmtCount(approvals.schedules)}</dd></div>
          </dl>
        </section>

        <section className="ls-panel">
          <div className="ls-flex-between ls-mb-2">
            <h3 className="ls-panel__title" style={{ marginBottom: 0 }}>{d.analystShortagesTitle}</h3>
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/open-shifts">{d.analystShortagesCta}</Link>
          </div>
          {shortageList.length === 0 ? <p className="ls-muted">{d.analystShortagesEmpty}</p> : (
            <div className="ls-table-wrap">
              <table className="ls-table">
                <thead><tr><th>{strings.nav.sites}</th><th>{d.analystShortagesOpen}</th></tr></thead>
                <tbody>
                  {shortageList.map((item) => (
                    <tr key={String(item.schedule_id)}>
                      <td>{String(item.site_name ?? "")} · {t(d.analystShortageWeek, { week: String(item.week_start ?? "") })}</td>
                      <td>{fmtCount(item.open_shifts)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="ls-panel">
          <div className="ls-flex-between ls-mb-2">
            <h3 className="ls-panel__title" style={{ marginBottom: 0 }}>{d.analystAlertsTitle}</h3>
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/insights">{d.analystAlertsCta}</Link>
          </div>
          {alertItems.length === 0 ? <p className="ls-muted">{d.analystAlertsEmpty}</p> : (
            <ul className="ls-alert-list">
              {alertItems.map((item) => (
                <li key={String(item.id)}>
                  <Link className="ls-inline-link" to={String(item.link ?? "/insights")}>{String(item.title ?? "")}</Link>
                  {item.body ? <div className="ls-muted">{String(item.body)}</div> : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}

export function DashboardPage() {
  const { user } = useAuth();
  const role = asRoleCode(user?.role_code ?? "ess");
  const isAdmin = role === "admin";
  const name = user?.display_name?.trim() || user?.email?.split("@")[0] || strings.dashboard.greetingFallback;

  const query = useQuery({
    queryKey: ["dashboard", role],
    queryFn: async () => {
      const res = await dashboardApi.get();
      if (!res.ok) throw new Error(res.error.detail || strings.dashboard.loadError);
      return res.data;
    },
    staleTime: 30_000,
  });
  const data = query.data;

  return (
    <div className="ls-dashboard">
      <section className="ls-dashboard-hero" aria-label={strings.nav.dashboard}>
        <div>
          <p className="ls-dashboard-hero__eyebrow">{strings.dashboard.overviewLabel}</p>
          <h2 className="ls-dashboard-hero__title">{t(strings.dashboard.welcome, { name })}</h2>
          <p className="ls-dashboard-hero__body">{strings.dashboard.subtitle}</p>
        </div>
        {isAdmin ? (
          <Link className="ls-button" to="/setup">{strings.dashboard.setupCta}</Link>
        ) : null}
      </section>

      {query.isError ? <Alert kind="error">{strings.dashboard.loadError}</Alert> : null}

      {query.isPending ? <LoadingState label={strings.ui.loadingData} rows={4} /> : null}

      {data && isAdmin ? <AdminSections data={data} /> : null}
      {data && !isAdmin && role !== "ess" ? <OpsSections data={data} /> : null}

      <section aria-label={strings.dashboard.quickActions}>
        <h3 className="ls-section-title">{strings.dashboard.quickActions}</h3>
        <div className="ls-action-grid">
          {isAdmin ? (
            <>
              <Link className="ls-action-card" to="/users" aria-label={strings.dashboard.quickActionUsers}>
                <span className="ls-action-card__icon"><IconUsers /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionUsers}</span><span className="ls-action-card__hint">{strings.nav.users}</span></span>
              </Link>
              <Link className="ls-action-card" to="/imports" aria-label={strings.dashboard.quickActionImport}>
                <span className="ls-action-card__icon"><IconChart /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionImport}</span><span className="ls-action-card__hint">{strings.nav.imports}</span></span>
              </Link>
              <Link className="ls-action-card" to="/setup" aria-label={strings.dashboard.quickActionSetup}>
                <span className="ls-action-card__icon"><IconShield /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionSetup}</span><span className="ls-action-card__hint">{strings.setupWizard.title}</span></span>
              </Link>
              <Link className="ls-action-card" to="/admin/center" aria-label={strings.nav.adminCenter}>
                <span className="ls-action-card__icon"><IconShield /></span>
                <span><span className="ls-action-card__title">{strings.nav.adminCenter}</span><span className="ls-action-card__hint">{strings.adminCenter.title}</span></span>
              </Link>
            </>
          ) : (
            <>
              <Link className="ls-action-card" to="/approvals" aria-label={strings.dashboard.quickActionApprovals}>
                <span className="ls-action-card__icon"><IconClock /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionApprovals}</span><span className="ls-action-card__hint">{strings.nav.schedules}</span></span>
              </Link>
              <Link className="ls-action-card" to="/open-shifts" aria-label={strings.dashboard.quickActionOpenShifts}>
                <span className="ls-action-card__icon"><IconCalendar /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionOpenShifts}</span><span className="ls-action-card__hint">{strings.nav.schedules}</span></span>
              </Link>
              <Link className="ls-action-card" to="/reports" aria-label={strings.dashboard.quickActionReports}>
                <span className="ls-action-card__icon"><IconChart /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionReports}</span><span className="ls-action-card__hint">{strings.nav.reports}</span></span>
              </Link>
              <Link className="ls-action-card" to="/insights" aria-label={strings.dashboard.quickActionInsights}>
                <span className="ls-action-card__icon"><IconActivity /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionInsights}</span><span className="ls-action-card__hint">{strings.nav.insights}</span></span>
              </Link>
            </>
          )}
          {!isAdmin ? (
            <>
              <Link className="ls-action-card" to="/demand" aria-label={strings.dashboard.quickActionDemand}>
                <span className="ls-action-card__icon"><IconChart /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionDemand}</span><span className="ls-action-card__hint">{strings.nav.demand}</span></span>
              </Link>
              <Link className="ls-action-card" to="/forecast" aria-label={strings.dashboard.quickActionForecast}>
                <span className="ls-action-card__icon"><IconActivity /></span>
                <span><span className="ls-action-card__title">{strings.dashboard.quickActionForecast}</span><span className="ls-action-card__hint">{strings.nav.forecast}</span></span>
              </Link>
            </>
          ) : null}
        </div>
      </section>
    </div>
  );
}
