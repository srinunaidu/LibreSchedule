// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "../auth/AuthProvider";
import { asRoleCode } from "../api";
import { setupApi, type SetupStatus } from "../api/setup";
import { strings } from "../i18n/strings";

/** Admin/Analyst landing page (B25 fills in real content). */
export function DashboardPage() {
  const { user } = useAuth();
  const isAdmin = user ? asRoleCode(user.role_code) === "admin" : false;
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  useEffect(() => {
    if (!isAdmin) return;
    void setupApi.status().then((r) => { if (r.ok) setSetup(r.data); });
  }, [isAdmin]);
  return (
    <div>
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.nav.dashboard}</h2>
          <p className="ls-page-header__desc">{strings.home.dashboardPlaceholder}</p>
        </div>
      </header>
      <p>{user?.display_name ?? user?.email}</p>
      {isAdmin && setup && !setup.configured && (
        <div className="card" role="status" style={{ padding: 16, marginTop: 16 }}>
          <strong>First-run setup</strong>
          <p>Your organisation is not configured yet.</p>
          <Link className="btn" to="/setup">Open setup wizard</Link>
        </div>
      )}
    </div>
  );
}
