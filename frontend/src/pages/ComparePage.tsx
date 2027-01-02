// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { PublicInfoShell } from "../components/PublicInfoShell";
import { strings } from "../i18n/strings";

export function ComparePage() {
  const c = strings.compare;
  const rows: Array<[string, string, string, string]> = [
    [c.colCapability, c.colSpreadsheets, c.colClosedSaas, c.colOpenSchedule],
    [c.rowHosting, c.spreadsheetsHosting, c.closedHosting, c.openScheduleHosting],
    [c.rowOffline, c.spreadsheetsOffline, c.closedOffline, c.openScheduleOffline],
    [c.rowScheduling, c.spreadsheetsScheduling, c.closedScheduling, c.openScheduleScheduling],
    [c.rowForecasting, c.spreadsheetsForecasting, c.closedForecasting, c.openScheduleForecasting],
    [c.rowEss, c.spreadsheetsEss, c.closedEss, c.openScheduleEss],
    [c.rowImports, c.spreadsheetsImports, c.closedImports, c.openScheduleImports],
    [c.rowReporting, c.spreadsheetsReporting, c.closedReporting, c.openScheduleReporting],
    [c.rowCost, c.spreadsheetsCost, c.closedCost, c.openScheduleCost],
    [c.rowPayroll, c.spreadsheetsPayroll, c.closedPayroll, c.openSchedulePayroll],
    [c.rowMobile, c.spreadsheetsMobile, c.closedMobile, c.openScheduleMobile],
  ];
  return (
    <PublicInfoShell>
      <p className="ls-eyebrow">{c.eyebrow}</p>
      <h1 className="ls-public-title">{c.title}</h1>
      <p className="ls-public-lead">{c.lead}</p>

      <div className="ls-table-wrap ls-mb-4">
        <table className="ls-table">
          <caption className="ls-visually-hidden">{c.tableCaption}</caption>
          <thead>
            <tr>{rows[0].map((cell) => <th key={cell}>{cell}</th>)}</tr>
          </thead>
          <tbody>
            {rows.slice(1).map((row) => (
              <tr key={row[0]}>
                <td><strong>{row[0]}</strong></td>
                <td>{row[1]}</td>
                <td>{row[2]}</td>
                <td>{row[3]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <section className="ls-panel ls-mb-4">
        <h2 className="ls-panel__title">{c.truthTitle}</h2>
        <div className="grid-2">
          <div>
            <h3>{c.truthForTitle}</h3>
            <ul className="ls-trust-list" style={{ flexDirection: "column", alignItems: "flex-start" }}>
              <li>{c.truthFor1}</li>
              <li>{c.truthFor2}</li>
              <li>{c.truthFor3}</li>
              <li>{c.truthFor4}</li>
            </ul>
          </div>
          <div>
            <h3>{c.truthNotTitle}</h3>
            <ul className="ls-trust-list" style={{ flexDirection: "column", alignItems: "flex-start" }}>
              <li>{c.truthNot1}</li>
              <li>{c.truthNot2}</li>
              <li>{c.truthNot3}</li>
              <li>{c.truthNot4}</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="ls-panel">
        <h2 className="ls-panel__title">{c.ctaTitle}</h2>
        <p className="ls-muted">{c.ctaBody}</p>
        <div className="ls-public-cta-row">
          <Link className="ls-button" to="/signup">{c.ctaPrimary}</Link>
          <Link className="ls-button ls-button--secondary" to="/docs">{c.ctaSecondary}</Link>
        </div>
      </section>
    </PublicInfoShell>
  );
}
