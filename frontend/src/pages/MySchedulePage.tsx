// SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";

import { schedulesApi, type MeScheduleItem } from "../api/schedules";
import { IconCalendar, IconClock } from "../components/icons";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

function mondayOf(d: Date): Date {
  const x = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const day = x.getUTCDay() || 7;
  x.setUTCDate(x.getUTCDate() - (day - 1));
  return x;
}
function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}
function addDays(d: Date, n: number): Date {
  const x = new Date(d);
  x.setUTCDate(x.getUTCDate() + n);
  return x;
}

export function MySchedulePage() {
  const [items, setItems] = useState<MeScheduleItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"week" | "month">("week");
  const [anchor, setAnchor] = useState(() => mondayOf(new Date()));

  const today = iso(new Date());
  const range = useMemo(() => {
    if (view === "week") {
      return { from: iso(anchor), to: iso(addDays(anchor, 6)) };
    }
    const start = new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth(), 1));
    const end = new Date(Date.UTC(anchor.getUTCFullYear(), anchor.getUTCMonth() + 1, 0));
    return { from: iso(start), to: iso(end) };
  }, [view, anchor]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      const res = await schedulesApi.meSchedule(range);
      if (cancelled) return;
      if (res.ok) setItems(res.data.items);
      else setError(res.error.detail ?? strings.dashboard.loadError);
      setLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [range]);

  const upcoming = items.filter((i) => i.date >= today).slice(0, 8);

  function shiftRange(dir: -1 | 1) {
    if (view === "week") setAnchor((a) => addDays(a, dir * 7));
    else setAnchor((a) => new Date(Date.UTC(a.getUTCFullYear(), a.getUTCMonth() + dir, 1)));
  }

  const periodLabel =
    view === "week"
      ? `${range.from} – ${range.to}`
      : anchor.toLocaleString(undefined, { month: "long", year: "numeric", timeZone: "UTC" });

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.nav.mySchedule} description={strings.mySchedule.subtitle} />

      {error ? (
        <div className="ls-alert ls-alert--error" role="alert">
          {error}
        </div>
      ) : null}

      <section className="ls-panel">
        <div className="ls-panel__header" style={{ gap: 12, flexWrap: "wrap" }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button className="ls-button ls-button--secondary" type="button" onClick={() => shiftRange(-1)} aria-label="Previous">
              ←
            </button>
            <strong>{periodLabel}</strong>
            <button className="ls-button ls-button--secondary" type="button" onClick={() => shiftRange(1)} aria-label="Next">
              →
            </button>
            <button className="ls-button ls-button--ghost" type="button" onClick={() => setAnchor(mondayOf(new Date()))}>
              {strings.mySchedule.today}
            </button>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className={`ls-button ${view === "week" ? "ls-button--primary" : "ls-button--secondary"}`}
              type="button"
              onClick={() => setView("week")}
            >
              {strings.mySchedule.viewWeek}
            </button>
            <button
              className={`ls-button ${view === "month" ? "ls-button--primary" : "ls-button--secondary"}`}
              type="button"
              onClick={() => setView("month")}
            >
              {strings.mySchedule.viewMonth}
            </button>
          </div>
        </div>

        {loading ? (
          <LoadingState label={strings.common.loading} />
        ) : items.length === 0 ? (
          <div className="ls-empty">
            <h3 className="ls-panel__title">{strings.mySchedule.emptyTitle}</h3>
            <p className="ls-empty__message">{strings.mySchedule.emptyBody}</p>
          </div>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{strings.schedules.date}</th>
                  <th>{strings.schedules.colShiftTemplate}</th>
                  <th>{strings.schedules.colSource}</th>
                  <th>{strings.schedules.colLocked}</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => {
                  const isToday = a.date === today;
                  return (
                    <tr key={a.assignment_id} style={isToday ? { fontWeight: 600, outline: "2px solid var(--ls-color-primary, #2563eb)" } : undefined}>
                      <td>
                        {a.date}
                        {isToday ? <span className="ls-badge" style={{ marginLeft: 8 }}>{strings.mySchedule.today}</span> : null}
                      </td>
                      <td>{a.shift_template_id}</td>
                      <td>{a.source}</td>
                      <td>{a.locked ? strings.schedules.yes : strings.schedules.no}</td>
                      <td>
                        {a.change_kind === "new" ? <span className="ls-badge ls-badge--success">{strings.mySchedule.badgeNew}</span> : null}
                        {a.change_kind === "changed" ? <span className="ls-badge ls-badge--warning">{strings.mySchedule.badgeChanged}</span> : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.mySchedule.upcoming}</h3>
        </div>
        {upcoming.length === 0 ? (
          <p className="ls-empty__message">{strings.mySchedule.noUpcoming}</p>
        ) : (
          <ul className="ls-list" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {upcoming.map((a) => (
              <li key={a.assignment_id} style={{ padding: "8px 0", borderBottom: "1px solid var(--ls-border, #e5e7eb)" }}>
                <strong>{a.date}</strong> — {strings.schedules.colShiftTemplate} #{a.shift_template_id}
                {a.change_kind ? (
                  <span className={`ls-badge ${a.change_kind === "new" ? "ls-badge--success" : "ls-badge--warning"}`} style={{ marginLeft: 8 }}>
                    {a.change_kind === "new" ? strings.mySchedule.badgeNew : strings.mySchedule.badgeChanged}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <h3 className="ls-section-title">{strings.mySchedule.quickLinks}</h3>
      <div className="ls-action-grid">
        <Link className="ls-action-card" to="/my-availability">
          <span className="ls-action-card__icon">
            <IconClock />
          </span>
          <span>
            <span className="ls-action-card__title">{strings.mySchedule.availabilityCta}</span>
            <span className="ls-action-card__hint">{strings.mySchedule.availabilityHint}</span>
          </span>
        </Link>
        <Link className="ls-action-card" to="/me/time-off">
          <span className="ls-action-card__icon">
            <IconCalendar />
          </span>
          <span>
            <span className="ls-action-card__title">{strings.mySchedule.timeOffCta}</span>
            <span className="ls-action-card__hint">{strings.mySchedule.timeOffHint}</span>
          </span>
        </Link>
      </div>
    </div>
  );
}
