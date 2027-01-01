// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { asRoleCode, type RoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { strings } from "../i18n/strings";

interface NavItem {
  to: string;
  label: string;
}

const NAV_BY_ROLE: Record<RoleCode, NavItem[]> = {
  admin: [
    { to: "/dashboard", label: strings.nav.dashboard },
    { to: "/users", label: strings.nav.users },
    { to: "/admin/signup-requests", label: strings.nav.signupRequests },
    { to: "/associates", label: strings.nav.associates },
    { to: "/org/sites", label: strings.nav.sites },
    { to: "/org/teams", label: strings.nav.teams },
    { to: "/org/job-roles-skills", label: strings.nav.jobRolesSkills },
    { to: "/org/shift-blocks", label: strings.nav.shiftBlocks },
    { to: "/org/shift-templates", label: strings.nav.shiftTemplates },
    { to: "/org/shift-patterns", label: strings.nav.shiftPatterns },
    { to: "/holidays", label: strings.nav.holidays },
    { to: "/demand", label: strings.nav.demand },
    { to: "/forecast", label: strings.nav.forecast },
    { to: "/time-off", label: strings.nav.timeOff },
    { to: "/audit-log", label: strings.nav.auditLog },
    { to: "/imports", label: strings.nav.imports },
    { to: "/backups", label: strings.nav.backups },
    { to: "/system-status", label: strings.nav.systemStatus },
    { to: "/settings", label: strings.nav.settings },
  ],
  analyst: [
    { to: "/dashboard", label: strings.nav.dashboard },
    { to: "/associates", label: strings.nav.associates },
    { to: "/org/sites", label: strings.nav.sites },
    { to: "/org/teams", label: strings.nav.teams },
    { to: "/org/job-roles-skills", label: strings.nav.jobRolesSkills },
    { to: "/org/shift-blocks", label: strings.nav.shiftBlocks },
    { to: "/org/shift-templates", label: strings.nav.shiftTemplates },
    { to: "/org/shift-patterns", label: strings.nav.shiftPatterns },
    { to: "/holidays", label: strings.nav.holidays },
    { to: "/demand", label: strings.nav.demand },
    { to: "/forecast", label: strings.nav.forecast },
    { to: "/time-off", label: strings.nav.timeOff },
    { to: "/audit-log", label: strings.nav.auditLog },
    { to: "/imports", label: strings.nav.imports },
    { to: "/system-status", label: strings.nav.systemStatus },
    { to: "/settings", label: strings.nav.settings },
  ],
  ess: [
    { to: "/my-schedule", label: strings.nav.mySchedule },
    { to: "/my-availability", label: strings.nav.myAvailability },
    { to: "/me/time-off", label: strings.nav.myTimeOff },
  ],
};

const TITLES: Array<[string, string]> = [
  ["/users", strings.nav.users],
  ["/admin/signup-requests", strings.nav.signupRequests],
  ["/associates", strings.nav.associates],
  ["/org/sites", strings.nav.sites],
  ["/org/teams", strings.nav.teams],
  ["/org/job-roles-skills", strings.nav.jobRolesSkills],
  ["/org/shift-blocks", strings.nav.shiftBlocks],
  ["/org/shift-templates", strings.nav.shiftTemplates],
  ["/org/shift-patterns", strings.nav.shiftPatterns],
  ["/holidays", strings.nav.holidays],
  ["/demand", strings.nav.demand],
  ["/forecast", strings.nav.forecast],
  ["/audit-log", strings.nav.auditLog],
  ["/imports", strings.nav.imports],
  ["/backups", strings.nav.backups],
  ["/system-status", strings.nav.systemStatus],
  ["/settings", strings.nav.settings],
  ["/time-off", strings.nav.timeOff],
  ["/dashboard", strings.nav.dashboard],
  ["/my-availability", strings.nav.myAvailability],
  ["/me/time-off", strings.nav.myTimeOff],
  ["/my-schedule", strings.nav.mySchedule],
  ["/change-password", strings.topbar.changePassword],
];

function pageTitle(pathname: string): string {
  const match = TITLES.find(([prefix]) => pathname.startsWith(prefix));
  return match ? match[1] : strings.app.name;
}

export function AppShell() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const navItems = user ? NAV_BY_ROLE[asRoleCode(user.role_code)] : [];

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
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
    <div className="ls-shell">
      <a className="ls-skip-link" href="#main-content">
        {strings.common.skipToContent}
      </a>

      <aside className="ls-sidebar" aria-label={strings.app.name}>
        <div className="ls-sidebar__brand">{strings.app.name}</div>
        <nav className="ls-sidebar__nav" aria-label={strings.app.name}>
          <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {navItems.map((item) => (
              <li key={item.to}>
                <NavLink className="ls-nav-link" to={item.to} end={item.to === "/dashboard"}>
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </aside>

      <div className="ls-main">
        <header className="ls-topbar">
          <h1 className="ls-topbar__title">{pageTitle(location.pathname)}</h1>
          <div className="ls-topbar__actions">
            <button
              className="ls-icon-button"
              type="button"
              aria-label={strings.topbar.notifications}
              title={strings.topbar.notifications}
            >
              <span aria-hidden="true">🔔</span>
            </button>

            <div className="ls-menu" ref={menuRef}>
              <button
                className="ls-icon-button"
                type="button"
                aria-label={strings.topbar.openMenu}
                aria-expanded={menuOpen}
                aria-haspopup="menu"
                onClick={() => setMenuOpen((open) => !open)}
              >
                <span aria-hidden="true">{user?.display_name?.charAt(0) ?? user?.email?.charAt(0) ?? "?"}</span>
              </button>
              {menuOpen ? (
                <div className="ls-menu__panel" role="menu">
                  <div className="ls-menu__identity">
                    <div className="ls-menu__identity-name">
                      {user?.display_name ?? user?.email}
                    </div>
                    <div className="ls-menu__identity-email">{user?.email}</div>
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
          <Outlet />
        </main>
      </div>
    </div>
  );
}
