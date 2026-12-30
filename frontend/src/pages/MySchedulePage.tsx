// SPDX-License-Identifier: Apache-2.0
import { strings } from "../i18n/strings";

/** ESS landing page (B24 fills in real content). */
export function MySchedulePage() {
  return (
    <div>
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.nav.mySchedule}</h2>
          <p className="ls-page-header__desc">{strings.home.mySchedulePlaceholder}</p>
        </div>
      </header>
    </div>
  );
}
