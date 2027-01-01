// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { BrandLogo } from "../components/Brand";
import { strings } from "../i18n/strings";
import { useRobotsMeta } from "../seo/useDocumentMeta";

function ErrorCard({
  code,
  title,
  body,
  referenceId,
}: {
  code: string;
  title: string;
  body: string;
  referenceId?: string | null;
}) {
  useRobotsMeta("noindex,nofollow");
  return (
    <div className="ls-error-page">
      <div className="ls-error-card">
        <BrandLogo tone="light" className="ls-error-logo" />
        <p className="ls-error-code">{code}</p>
        <h1 className="ls-error-title">{title}</h1>
        <p className="ls-error-body">{body}</p>
        {referenceId ? (
          <p className="ls-meta">
            {strings.common.referenceIdLabel}: <span className="ls-mono">{referenceId}</span>
          </p>
        ) : null}
        <Link className="ls-button" to="/">
          {strings.common.goHome}
        </Link>
      </div>
    </div>
  );
}

export function ForbiddenPage() {
  return (
    <ErrorCard
      code="403"
      title={strings.errors.forbiddenTitle}
      body={strings.errors.forbiddenBody}
    />
  );
}

export function NotFoundPage() {
  return (
    <ErrorCard
      code="404"
      title={strings.errors.notFoundTitle}
      body={strings.errors.notFoundBody}
    />
  );
}

/** 500 page: shows only a reference id — never a stack trace (AC-B03-11). */
export function ServerErrorPage({ referenceId }: { referenceId?: string | null }) {
  return (
    <ErrorCard
      code="500"
      title={strings.errors.serverErrorTitle}
      body={strings.errors.serverErrorBody}
      referenceId={referenceId}
    />
  );
}
