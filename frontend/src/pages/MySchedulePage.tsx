// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { IconCalendar, IconClock } from "../components/icons";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

/** ESS landing page: honest empty state until schedules are published. */
export function MySchedulePage() {
  return (
    <div>
      <PageHeader title={strings.nav.mySchedule} description={strings.mySchedule.subtitle} />

      <section className="ls-panel ls-mb-6">
        <div className="ls-empty">
          <h3 className="ls-panel__title">{strings.mySchedule.emptyTitle}</h3>
          <p className="ls-empty__message">{strings.mySchedule.emptyBody}</p>
        </div>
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
