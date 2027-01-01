// SPDX-License-Identifier: Apache-2.0
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";
import { AvailabilityPanel } from "./availability/AvailabilityPanel";

export function EssAvailabilityPage() {
  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.availability.selfTitle} description={strings.availability.title} />
      <AvailabilityPanel mode={{ kind: "self", canCreateDelete: true, canEdit: true }} />
    </div>
  );
}
