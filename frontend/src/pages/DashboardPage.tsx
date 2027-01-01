// SPDX-License-Identifier: Apache-2.0
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, asRoleCode } from "../api";
import { apiClient } from "../api/client";
import { holidaysApi } from "../api/holidays";
import { orgApi } from "../api/org";
import { setupApi } from "../api/setup";
import { workforceApi } from "../api/workforce";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import {
  IconActivity,
  IconBadge,
  IconCalendar,
  IconChart,
  IconMapPin,
  IconUserPlus,
  IconUsers,
} from "../components/icons";
import { LoadingState } from "../components/LoadingState";
import { StatCard } from "../components/ui";
import { strings, t } from "../i18n/strings";

interface Overview {
  users: number | null;
  pendingSignups: number | null;
  associates: number | null;
  pendingTimeOff: number | null;
  holidays: number | null;
  sites: number | null;
  setupConfigured: boolean | null;
  failed: boolean;
}

async function countPendingTimeOff(): Promise<number | null> {
  try {
    const res = (await apiClient.GET("/api/v1/time-off-requests" as never, {
      params: { query: { status: "submitted", page: 1, page_size: 100 } },
    } as never)) as unknown as { data?: { items?: unknown[] }; error?: unknown };
    if (res.error || !Array.isArray(res.data?.items)) {
      return null;
    }
    return res.data.items.length;
  } catch {
    return null;
  }
}

async function loadOverview(isAdmin: boolean): Promise<Overview> {
  const [usersRes, signupsRes, employeesRes, timeOff, holidaysRes, sitesRes, setupRes] =
    await Promise.all([
      isAdmin ? api.listUsers({ page: 1, page_size: 100 }) : Promise.resolve(null),
      isAdmin ? api.listSignupRequests({ status: "pending", page: 1, page_size: 1 }) : Promise.resolve(null),
      workforceApi.listEmployees({ page: 1, page_size: 1, archived: false }),
      countPendingTimeOff(),
      holidaysApi.list({ page: 1, page_size: 1 }),
      orgApi.list("sites", { page: 1, page_size: 1, archived: false }),
      isAdmin ? setupApi.status() : Promise.resolve(null),
    ]);

  let failed = false;

  let users: number | null = null;
  if (usersRes) {
    if (usersRes.ok) {
      users = usersRes.data.items.filter((u) => u.active).length;
    } else {
      failed = true;
    }
  }

  let pendingSignups: number | null = null;
  if (signupsRes) {
    if (signupsRes.ok) {
      pendingSignups = signupsRes.data.total;
    } else {
      failed = true;
    }
  }

  let associates: number | null = null;
  if (employeesRes.ok) {
    associates = employeesRes.data.total;
  } else {
    failed = true;
  }

  let holidays: number | null = null;
  if (holidaysRes.ok) {
    holidays = holidaysRes.data.total;
  } else {
    failed = true;
  }

  let sites: number | null = null;
  if (sitesRes.ok) {
    sites = sitesRes.data.total;
  } else {
    failed = true;
  }

  let setupConfigured: boolean | null = null;
  if (setupRes) {
    if (setupRes.ok) {
      setupConfigured = setupRes.data.configured;
    } else {
      failed = true;
    }
  }

  return {
    users,
    pendingSignups,
    associates,
    pendingTimeOff: timeOff,
    holidays,
    sites,
    setupConfigured,
    failed,
  };
}

function formatCount(value: number | null): string {
  return value === null ? "—" : String(value);
}

/** Admin/Analyst landing page with live workload overview and quick actions. */
export function DashboardPage() {
  const { user } = useAuth();
  const role = asRoleCode(user?.role_code ?? "ess");
  const isAdmin = role === "admin";
  const name = user?.display_name?.trim() || user?.email?.split("@")[0] || strings.dashboard.greetingFallback;

  const overview = useQuery({
    queryKey: ["dashboard", "overview", role],
    queryFn: () => loadOverview(isAdmin),
    staleTime: 30_000,
  });

  const data = overview.data;
  const showSetup = isAdmin && data?.setupConfigured === false;

  return (
    <div className="ls-dashboard">
      <section className="ls-dashboard-hero" aria-label={strings.nav.dashboard}>
        <div>
          <p className="ls-dashboard-hero__eyebrow">{strings.dashboard.overviewLabel}</p>
          <h2 className="ls-dashboard-hero__title">
            {t(strings.dashboard.welcome, { name })}
          </h2>
          <p className="ls-dashboard-hero__body">{strings.dashboard.subtitle}</p>
        </div>
        {showSetup ? (
          <Link className="ls-button" to="/setup">
            {strings.dashboard.setupCta}
          </Link>
        ) : null}
      </section>

      {data?.failed ? <Alert kind="warning">{strings.dashboard.loadError}</Alert> : null}
      {overview.isError ? <Alert kind="error">{strings.dashboard.loadError}</Alert> : null}

      {showSetup ? (
        <section className="ls-panel ls-mb-6">
          <div className="ls-panel__header ls-mb-2">
            <div>
              <h3 className="ls-panel__title">{strings.dashboard.setupTitle}</h3>
              <p className="ls-panel__desc">{strings.dashboard.setupBody}</p>
            </div>
            <Link className="ls-button ls-button--primary" to="/setup">
              {strings.dashboard.setupCta}
            </Link>
          </div>
        </section>
      ) : null}

      {overview.isPending ? (
        <LoadingState label={strings.ui.loadingData} rows={3} />
      ) : (
        <section className="ls-stats-grid" aria-label={strings.dashboard.overviewLabel}>
          {isAdmin ? (
            <StatCard
              label={strings.dashboard.statUsers}
              value={formatCount(data?.users ?? null)}
              hint={strings.dashboard.statHintUsers}
              icon={<IconUsers />}
              tone="primary"
            />
          ) : null}
          {isAdmin ? (
            <StatCard
              label={strings.dashboard.statPendingSignups}
              value={formatCount(data?.pendingSignups ?? null)}
              hint={strings.dashboard.statHintPending}
              icon={<IconUserPlus />}
              tone={(data?.pendingSignups ?? 0) > 0 ? "warning" : "neutral"}
            />
          ) : null}
          <StatCard
            label={strings.dashboard.statAssociates}
            value={formatCount(data?.associates ?? null)}
            hint={strings.dashboard.statHintAssociates}
            icon={<IconBadge />}
            tone="success"
          />
          <StatCard
            label={strings.dashboard.statPendingTimeOff}
            value={formatCount(data?.pendingTimeOff ?? null)}
            hint={strings.dashboard.statHintTimeOff}
            icon={<IconCalendar />}
            tone={(data?.pendingTimeOff ?? 0) > 0 ? "warning" : "neutral"}
          />
          <StatCard
            label={strings.dashboard.statHolidays}
            value={formatCount(data?.holidays ?? null)}
            hint={strings.dashboard.statHintHolidays}
            icon={<IconActivity />}
            tone="neutral"
          />
          <StatCard
            label={strings.dashboard.statSites}
            value={formatCount(data?.sites ?? null)}
            hint={strings.dashboard.statHintSites}
            icon={<IconMapPin />}
            tone="primary"
          />
        </section>
      )}

      <section aria-label={strings.dashboard.quickActions}>
        <h3 className="ls-section-title">{strings.dashboard.quickActions}</h3>
        <div className="ls-action-grid">
          {isAdmin ? (
            <Link className="ls-action-card" to="/users" aria-label={strings.dashboard.quickActionUsers}>
              <span className="ls-action-card__icon">
                <IconUsers />
              </span>
              <span>
                <span className="ls-action-card__title">{strings.dashboard.quickActionUsers}</span>
                <span className="ls-action-card__hint">{strings.nav.users}</span>
              </span>
            </Link>
          ) : null}
          <Link className="ls-action-card" to="/imports" aria-label={strings.dashboard.quickActionImport}>
            <span className="ls-action-card__icon">
              <IconChart />
            </span>
            <span>
              <span className="ls-action-card__title">{strings.dashboard.quickActionImport}</span>
              <span className="ls-action-card__hint">{strings.nav.imports}</span>
            </span>
          </Link>
          <Link className="ls-action-card" to="/time-off" aria-label={strings.dashboard.quickActionTimeOff}>
            <span className="ls-action-card__icon">
              <IconCalendar />
            </span>
            <span>
              <span className="ls-action-card__title">{strings.dashboard.quickActionTimeOff}</span>
              <span className="ls-action-card__hint">{strings.nav.timeOff}</span>
            </span>
          </Link>
          <Link className="ls-action-card" to="/demand" aria-label={strings.dashboard.quickActionDemand}>
            <span className="ls-action-card__icon">
              <IconChart />
            </span>
            <span>
              <span className="ls-action-card__title">{strings.dashboard.quickActionDemand}</span>
              <span className="ls-action-card__hint">{strings.nav.demand}</span>
            </span>
          </Link>
          <Link className="ls-action-card" to="/forecast" aria-label={strings.dashboard.quickActionForecast}>
            <span className="ls-action-card__icon">
              <IconActivity />
            </span>
            <span>
              <span className="ls-action-card__title">{strings.dashboard.quickActionForecast}</span>
              <span className="ls-action-card__hint">{strings.nav.forecast}</span>
            </span>
          </Link>
          {isAdmin ? (
            <Link className="ls-action-card" to="/setup" aria-label={strings.dashboard.quickActionSetup}>
              <span className="ls-action-card__icon">
                <IconActivity />
              </span>
              <span>
                <span className="ls-action-card__title">{strings.dashboard.quickActionSetup}</span>
                <span className="ls-action-card__hint">{strings.setupWizard.title}</span>
              </span>
            </Link>
          ) : null}
        </div>
      </section>
    </div>
  );
}
