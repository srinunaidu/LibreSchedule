// SPDX-License-Identifier: Apache-2.0
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function SwapsPlaceholderPage() {
  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.swapsPlaceholder.title} description={strings.swapsPlaceholder.subtitle} />
      <section className="ls-panel">
        <div className="ls-empty">
          <h3 className="ls-panel__title">{strings.swapsPlaceholder.emptyTitle}</h3>
          <p className="ls-empty__message">{strings.swapsPlaceholder.emptyBody}</p>
        </div>
      </section>
    </div>
  );
}
