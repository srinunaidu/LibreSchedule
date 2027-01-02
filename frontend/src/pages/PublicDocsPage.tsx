// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { PublicInfoShell } from "../components/PublicInfoShell";
import { strings } from "../i18n/strings";

const DOCS_BASE = "https://github.com/srinunaidu/LibreSchedule/blob/main/docs";

export function PublicDocsPage() {
  const d = strings.publicDocs;
  return (
    <PublicInfoShell>
      <p className="ls-eyebrow">{d.eyebrow}</p>
      <h1 className="ls-public-title">{d.title}</h1>
      <p className="ls-public-lead">{d.lead}</p>

      <div className="grid-2">
        <section className="ls-panel">
          <h2 className="ls-panel__title">{d.quickstartTitle}</h2>
          <p className="ls-muted">{d.quickstartBody}</p>
          <ol>
            <li>{d.quickstartStep1}</li>
            <li>{d.quickstartStep2}</li>
            <li>{d.quickstartStep3}</li>
          </ol>
        </section>

        <section className="ls-panel">
          <h2 className="ls-panel__title">{d.installTitle}</h2>
          <p className="ls-muted">{d.installBody}</p>
          <pre><code>{d.installCmd}</code></pre>
        </section>

        <section className="ls-panel">
          <h2 className="ls-panel__title">{d.offlineTitle}</h2>
          <p className="ls-muted">{d.offlineBody}</p>
          <pre><code>{d.offlineCmd}</code></pre>
        </section>

        <section className="ls-panel">
          <h2 className="ls-panel__title">{d.guidesTitle}</h2>
          <ul className="ls-link-row" style={{ flexDirection: "column", alignItems: "flex-start" }}>
            <li><a className="ls-inline-link" href={`${DOCS_BASE}/install.md`}>{d.installTitle}</a></li>
            <li><a className="ls-inline-link" href={`${DOCS_BASE}/admin-guide.md`}>{d.guideAdmin}</a></li>
            <li><a className="ls-inline-link" href={`${DOCS_BASE}/user-guide.md`}>{d.guideUser}</a></li>
            <li><a className="ls-inline-link" href={`${DOCS_BASE}/api.md`}>{d.guideApi}</a></li>
            <li><a className="ls-inline-link" href={`${DOCS_BASE}/runbook.md`}>{d.guideRunbook}</a></li>
          </ul>
        </section>
      </div>
      <p className="ls-mt-4">
        <Link className="ls-inline-link" to="/">{d.backHome}</Link>
        {" · "}
        <Link className="ls-inline-link" to="/compare">{strings.landing.navCompare}</Link>
      </p>
    </PublicInfoShell>
  );
}
