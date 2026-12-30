// SPDX-License-Identifier: Apache-2.0
import { useAuth } from "../auth/AuthProvider";
import { strings } from "../i18n/strings";

/** Admin/Analyst landing page (B25 fills in real content). */
export function DashboardPage() {
  const { user } = useAuth();
  return (
    <div>
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.nav.dashboard}</h2>
          <p className="ls-page-header__desc">{strings.home.dashboardPlaceholder}</p>
        </div>
      </header>
      <p>
        {user?.display_name ?? user?.email}
      </p>
    </div>
  );
}
