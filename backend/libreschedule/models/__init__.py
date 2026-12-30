# SPDX-License-Identifier: Apache-2.0
"""SQLAlchemy ORM models.

No domain models exist at B01 (baseline). Later slices import their models
here so ``Base.metadata`` stays complete for Alembic and the schema guard test.
"""

from __future__ import annotations

__all__: list[str] = []
