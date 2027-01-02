// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState, type ComponentType, type SVGProps } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { asRoleCode, type RoleCode } from "../api";
import { notificationsApi } from "../api/notifications";
import { useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";
import { AnnouncementBanner } from "./AnnouncementBanner";
import { BrandLogo, BrandMark } from "./Brand";
import {
  IconActivity,
  IconBadge,
  IconBell,
  IconBriefcase,
  IconCalendar,
  IconChart,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconDashboard,
  IconDatabase,
  IconFile,
  IconLayers,
  IconMapPin,
  IconMenu,
  IconRepeat,
  IconSettings,
  IconShield,
  IconSparkle,
  IconSun,
  IconUpload,
  IconUserPlus,
  IconUsers,
} from "./icons";

type IconComponent = ComponentType<SVGProps<SVGSVGElement>>;

interface NavItem {
  to: string;
  label: string;
  icon: IconComponent;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const { nav: N } = strings;

const ADMIN_GROUPS: NavGroup[] = [
  {
    label: N.sectionOverview,
    items: [{ to: "/dashboard", label: N.dashboard, icon: IconDashboard }],
  },
  {
    label: N.sectionPeople,
    items: [
      { to: "/users", label: N.users, icon: IconUsers },
      { to: "/admin/signup-requests", label: N.signupRequests, icon: IconUserPlus },
      { to: "/associates", label: N.associates, icon: IconBadge },
      { to: "/time-off", label: N.timeOff, icon: IconSun },
      { to: "/approvals", label: "Approvals inbox", icon: IconBadge },
      { to: "/open-shifts", label: "Open shifts", icon: IconCalendar },
    ],
  },
  {
    label: N.sectionOrganisation,
    items: [
      { to: "/org/sites", label: N.sites, icon: IconMapPin },
      { to: "/org/teams", label: N.teams, icon: IconUsers },
      { to: "/org/job-roles-skills", label: N.jobRolesSkills, icon: IconBriefcase },
      { to: "/org/shift-blocks", label: N.shiftBlocks, icon: IconLayers },
      { to: "/org/shift-templates", label: N.shiftTemplates, icon: IconClock },
      { to: "/org/shift-patterns", label: N.shiftPatterns, icon: IconRepeat },
    ],
  },
  {
    label: N.sectionPlanning,
    items: [
      { to: "/holidays", label: N.holidays, icon: IconCalendar },
      { to: "/demand", label: N.demand, icon: IconChart },
      { to: "/forecast", label: N.forecast, icon: IconActivity },
      { to: "/schedules", label: N.schedules, icon: IconCalendar },
      { to: "/schedules/view", label: N.scheduleView, icon: IconCalendar },
      { to: "/reports", label: N.reports, icon: IconChart },
      { to: "/insights", label: N.insights, icon: IconActivity },
      { to: "/automation", label: N.automation, icon: IconClock },
    ],
  },
  {
    label: N.sectionAdministration,
    items: [
      { to: "/admin/center", label: N.adminCenter, icon: IconShield },
      { to: "/imports", label: N.imports, icon: IconUpload },
      { to: "/audit-log", label: N.auditLog, icon: IconFile },
      { to: "/admin/schedule-audit", label: N.scheduleAudit, icon: IconFile },
      { to: "/backups", label: N.backups, icon: IconDatabase },
      { to: "/system-status", label: N.systemStatus, icon: IconShield },
      { to: "/setup", label: strings.setupWizard.title, icon: IconSparkle },
      { to: "/settings", label: N.settings, icon: IconSettings },
    ],
  },
];

const ANALYST_GROUPS: NavGroup[] = ADMIN_GROUPS.map((group) => ({
  label: group.label,
  items: group.items.filter(
    (item) =>
      ![
        "/users",
        "/admin/signup-requests",
        "/backups",
        "/setup",
        "/imports",
        "/admin/center",
        "/admin/schedule-audit",
      ].includes(item.to),
  ),
}));

const MANAGER_GROUPS: NavGroup[] = ANALYST_GROUPS.map((group) => ({
  label: group.label,
  items: group.items.filter(
    (item) => !["/audit-log", "/system-status", "/automation"].includes(item.to),
  ),
}));

const ESS_GROUPS: NavGroup[] = [
  {
    label: N.sectionMyWork,
    items: [
      { to: "/my-schedule", label: N.mySchedule, icon: IconCalendar },
      { to: "/me/time-off", label: N.myTimeOff, icon: IconSun },
      { to: "/my-availability", label: N.myAvailability, icon: IconClock },
      { to: "/me/swaps", label: N.mySwaps, icon: IconRepeat },
      { to: "/me/notifications", label: N.notifications, icon: IconBell },
      { to: "/me/profile", label: N.profile, icon: IconUsers },
    ],
  },
];

const NAV_BY_ROLE: Record<RoleCode, NavGroup[]> = {
  admin: ADMIN_GROUPS,
  manager: MANAGER_GROUPS,
  analyst: ANALYST_GROUPS,
  ess: ESS_GROUPS,
};

const TITLES: Array<[string, string]> = [
  ["/users", N.users],
  ["/admin/center", N.adminCenter],
  ["/admin/signup-requests", N.signupRequests],
  ["/associates", N.associates],
  ["/org/sites", N.sites],
  ["/org/teams", N.teams],
  ["/org/job-roles-skills", N.jobRolesSkills],
  ["/org/shift-blocks", N.shiftBlocks],
  ["/org/shift-templates", N.shiftTemplates],
  ["/org/shift-patterns", N.shiftPatterns],
  ["/holidays", N.holidays],
  ["/demand", N.demand],
  ["/forecast", N.forecast],
  ["/schedules", N.schedules],
  ["/insights", N.insights],
  ["/audit-log", N.auditLog],
  ["/admin/schedule-audit", N.scheduleAudit],
  ["/imports", N.imports],
  ["/backups", N.backups],
  ["/system-status", N.systemStatus],
  ["/setup", strings.setupWizard.title],
  ["/settings", N.settings],
  ["/time-off", N.timeOff],
  ["/approvals", "Approvals inbox"],
  ["/open-shifts", "Open shifts"],
  ["/dashboard", N.dashboard],
  ["/my-availability", N.myAvailability],
  ["/me/time-off", N.myTimeOff],
  ["/me/swaps", N.mySwaps],
  ["/me/notifications", N.notifications],
  ["/me/profile", N.profile],
  ["/my-schedule", N.mySchedule],
  ["/change-password", strings.topbar.changePassword],
];

function pageTitle(pathname: string): string {
  const match = TITLES.find(([prefix]) => pathname.startsWith(prefix));
  return match ? match[1] : strings.app.name;
}

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem("ls.sidebar.collapsed") === "1";
  } catch {
    return false;
  }
}

export function AppShell() {
  useRobotsMeta("noindex,nofollow");
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [unreadCount, setUnreadCount] = useState(0);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const mobileButtonRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);

  const role = user ? asRoleCode(user.role_code) : "ess";
  const navGroups = NAV_BY_ROLE[role];
  const initials = (user?.display_name ?? user?.email ?? "?").trim().charAt(0).toUpperCase() || "?";

  useEffect(() => {
    if (role !== "ess") return;
    let cancelled = false;
    const load = async () => {
      const res = await notificationsApi.list({ unread_only: true, limit: 1 });
      if (!cancelled && res.ok) setUnreadCount(res.data.unread_count);
    };
    void load();
    const t = window.setInterval(() => { void load(); }, 30000);
    return () => { cancelled = true; window.clearInterval(t); };
  }, [role, location.pathname]);

  useEffect(() => {
    setMenuOpen(false);
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    try {
      window.localStorage.setItem("ls.sidebar.collapsed", collapsed ? "1" : "0");
    } catch {
      // Storage may be unavailable (private mode); collapse still works in memory.
    }
  }, [collapsed]);

  useEffect(() => {
    if (!mobileOpen) {
      return;
    }
    const firstLink = sidebarRef.current?.querySelector<HTMLElement>("a, button");
    firstLink?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileOpen(false);
        mobileButtonRef.current?.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    }
    function onPointer(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onPointer);
    };
  }, []);

  async function handleSignOut() {
    await signOut();
    navigate("/signin", { replace: true });
  }

  return (
    <div className={`ls-shell${collapsed ? " ls-shell--collapsed" : ""}`}>
      <a className="ls-skip-link" href="#main-content">
        {strings.common.skipToContent}
      </a>

      <aside
        id="ls-sidebar"
        ref={sidebarRef}
        className={`ls-sidebar${mobileOpen ? " ls-sidebar--open" : ""}`}
        aria-label={strings.app.name}
      >
        <div className="ls-sidebar__brand">
          <Link
            className="ls-sidebar__brand-home"
            to={roleHome(role)}
            aria-label={strings.app.name}
          >
            <BrandLogo tone="dark" className="ls-sidebar__brand-logo" />
            <BrandMark tone="dark" className="ls-sidebar__brand-mark" />
          </Link>
          <button
            className="ls-sidebar__collapse"
            type="button"
            aria-label={collapsed ? strings.topbar.expandSidebar : strings.topbar.collapseSidebar}
            title={collapsed ? strings.topbar.expandSidebar : strings.topbar.collapseSidebar}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <IconChevronRight /> : <IconChevronLeft />}
          </button>
        </div>

        <nav className="ls-sidebar__nav" aria-label={strings.app.name}>
          {navGroups.map((group) => (
            <div className="ls-nav-group" key={group.label}>
              <div className="ls-nav-section">{group.label}</div>
              <ul className="ls-nav-list">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.to}>
                      <NavLink
                        className="ls-nav-link"
                        to={item.to}
                        end={item.to === "/dashboard" || item.to === "/my-schedule"}
                        title={collapsed ? item.label : undefined}
                      >
                        <span className="ls-nav-link__icon">
                          <Icon />
                        </span>
                        <span className="ls-nav-link__label">{item.label}</span>
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
      </aside>

      {mobileOpen ? (
        <button
          className="ls-backdrop"
          type="button"
          aria-label={strings.topbar.closeNavigation}
          onClick={() => {
            setMobileOpen(false);
            mobileButtonRef.current?.focus();
          }}
        />
      ) : null}

      <div className="ls-main">
        <header className="ls-topbar">
          <div className="ls-topbar__left">
            <button
              ref={mobileButtonRef}
              className="ls-icon-button ls-topbar__menu"
              type="button"
              aria-label={strings.topbar.openNavigation}
              aria-controls="ls-sidebar"
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen((open) => !open)}
            >
              <IconMenu />
            </button>
            <BrandMark tone="light" className="ls-topbar__brand-mark" />
            <h1 className="ls-topbar__title">{pageTitle(location.pathname)}</h1>
          </div>
          <div className="ls-topbar__actions">
            <button
              className="ls-icon-button ls-topbar__notify"
              type="button"
              aria-label={unreadCount > 0 ? `${strings.topbar.notifications} (${unreadCount} unread)` : strings.topbar.notifications}
              title={strings.topbar.notifications}
              onClick={() => { if (role === "ess") navigate("/me/notifications"); }}
            >
              <IconBell />
              {unreadCount > 0 ? <span className="ls-icon-button__dot" aria-hidden="true" /> : null}
            </button>

            <div className="ls-menu" ref={menuRef}>
              <button
                ref={menuButtonRef}
                className="ls-avatar-button"
                type="button"
                aria-label={strings.topbar.openMenu}
                aria-expanded={menuOpen}
                aria-haspopup="menu"
                onClick={() => setMenuOpen((open) => !open)}
              >
                <span className="ls-avatar" aria-hidden="true">
                  {initials}
                </span>
                <span className="ls-avatar-button__meta">
                  <span className="ls-avatar-button__name">
                    {user?.display_name ?? user?.email}
                  </span>
                  <span className="ls-avatar-button__role">{strings.roles[role]}</span>
                </span>
                <span className="ls-avatar-button__chevron" aria-hidden="true">
                  ▾
                </span>
              </button>
              {menuOpen ? (
                <div className="ls-menu__panel" role="menu">
                  <div className="ls-menu__identity">
                    <div className="ls-menu__identity-name">
                      {user?.display_name ?? user?.email}
                    </div>
                    <div className="ls-menu__identity-email">{user?.email}</div>
                    <div className="ls-menu__identity-role">{strings.roles[role]}</div>
                  </div>
                  <Link className="ls-menu__item" role="menuitem" to="/change-password">
                    {strings.topbar.changePassword}
                  </Link>
                  <button
                    className="ls-menu__item ls-menu__item--danger"
                    type="button"
                    role="menuitem"
                    onClick={handleSignOut}
                  >
                    {strings.topbar.signOut}
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <main id="main-content" className="ls-content" tabIndex={-1}>
          <AnnouncementBanner />
          <Outlet />
        </main>

        {role === "ess" ? (
          <nav className="ls-bottom-nav" aria-label={strings.nav.sectionMyWork}>
            {ESS_GROUPS[0].items.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className="ls-bottom-nav__link"
                  end={item.to === "/my-schedule"}
                >
                  <span className="ls-bottom-nav__icon"><Icon /></span>
                  <span className="ls-bottom-nav__label">{item.label}</span>
                  {item.to === "/me/notifications" && unreadCount > 0 ? (
                    <span className="ls-bottom-nav__badge" aria-label={`${unreadCount} unread`}>{unreadCount}</span>
                  ) : null}
                </NavLink>
              );
            })}
          </nav>
        ) : null}
      </div>
    </div>
  );
}
