// SPDX-License-Identifier: Apache-2.0
import { strings } from "../i18n/strings";
import { AvailabilityPanel } from "./availability/AvailabilityPanel";

export function EssAvailabilityPage() {
  return (
    <div>
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.availability.selfTitle}</h2>
          <p className="ls-page-header__desc">{strings.availability.title}</p>
        </div>
      </header>
      <AvailabilityPanel mode={{ kind: "self", canCreateDelete: true, canEdit: true }} />
    </div>
  );
}
