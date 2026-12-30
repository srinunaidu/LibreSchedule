# SPDX-License-Identifier: Apache-2.0
"""Offset pagination helper (foundation §9: page/page_size, default 50, max 100)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from libreschedule.errors import ProblemError

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class Page:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def parse_pagination(page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> Page:
    """Validate and normalize pagination parameters (raises 422 on bad input)."""
    if page < 1:
        raise ProblemError(status=422, code="validation_error", detail="page must be >= 1")
    if page_size < 1:
        raise ProblemError(
            status=422, code="validation_error", detail="page_size must be >= 1"
        )
    if page_size > MAX_PAGE_SIZE:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail=f"page_size must be <= {MAX_PAGE_SIZE}",
        )
    return Page(page=page, page_size=page_size)


def page_response(items: list[Any], total: int, page: Page) -> dict[str, Any]:
    """Build the standard ``{items, total, page, page_size}`` envelope."""
    return {
        "items": items,
        "total": total,
        "page": page.page,
        "page_size": page.page_size,
    }
