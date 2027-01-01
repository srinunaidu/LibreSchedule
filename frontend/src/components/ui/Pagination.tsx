// SPDX-License-Identifier: Apache-2.0
import { strings, t } from "../../i18n/strings";
import { Button } from "./Button";

export function Pagination({
  page,
  totalPages,
  onPage,
}: {
  page: number;
  totalPages: number;
  onPage: (page: number) => void;
}) {
  if (totalPages <= 1) {
    return null;
  }
  return (
    <nav className="ls-pagination" aria-label={strings.ui.pageInfo}>
      <Button
        variant="secondary"
        size="sm"
        disabled={page <= 1}
        onClick={() => onPage(Math.max(1, page - 1))}
      >
        {strings.common.previous}
      </Button>
      <span className="ls-pagination__info">
        {t(strings.ui.pageInfo, { page, total: totalPages })}
      </span>
      <Button
        variant="secondary"
        size="sm"
        disabled={page >= totalPages}
        onClick={() => onPage(Math.min(totalPages, page + 1))}
      >
        {strings.common.next}
      </Button>
    </nav>
  );
}
