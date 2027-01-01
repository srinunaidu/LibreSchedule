// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { schedulesApi, type MeScheduleItem } from "../api/schedules";
import { IconCalendar, IconClock } from "../components/icons";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function MySchedulePage() {
  const [items, setItems] = useState<MeScheduleItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      const res = await schedulesApi.meSchedule();
      if (res.ok) setItems(res.data.items);
      else setError(res.error.detail ?? strings.dashboard.loadError);
      setLoading(false);
    })();
  }, []);

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.nav.mySchedule} description={strings.mySchedule.subtitle} />

      {error ? (
        <div className="ls-alert ls-alert--error" role="alert">
          {error}
        </div>
      ) : null}

      <section className="ls-panel">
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
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr key={a.assignment_id}>
                    <td>{a.date}</td>
                    <td>{a.shift_template_id}</td>
                    <td>{a.source}</td>
                    <td>{a.locked ? strings.schedules.yes : strings.schedules.no}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
