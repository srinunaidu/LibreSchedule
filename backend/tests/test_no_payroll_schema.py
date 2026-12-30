# SPDX-License-Identifier: Apache-2.0
"""Schema guard (AD-18): no payroll/rate/salary/compensation tables or columns.

At the B01 baseline the ORM metadata is empty and the baseline migration has
no tables, so the checks pass vacuously; the test exists so any later slice
that introduces a monetary concept fails CI.
"""

from __future__ import annotations

import re
from pathlib import Path

from libreschedule import models
from libreschedule.db import Base

MIGRATIONS_VERSIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "versions"

PAYROLL_TERM = re.compile(
    r"\b(pay|payroll|salary|salaries|wage|wages|rate|rates|tax|taxes|bonus|bonuses|compensation)\b",
    re.IGNORECASE,
)

CREATE_TABLE_PATTERN = re.compile(r"create_table\(\s*[\"']([^\"']+)[\"']")


def _normalize(identifier: str) -> str:
    return identifier.replace("_", " ")


def test_metadata_is_importable() -> None:
    assert models is not None
    assert isinstance(Base.metadata.tables, dict)


def test_metadata_has_no_payroll_tables_or_columns() -> None:
    for table in Base.metadata.tables.values():
        assert not PAYROLL_TERM.search(_normalize(table.name)), (
            f"payroll-like table name: {table.name}"
        )
        for column in table.columns:
            qualified = f"{table.name}.{column.name}"
            assert not PAYROLL_TERM.search(_normalize(column.name)), (
                f"payroll-like column name: {qualified}"
            )


def test_migrations_create_no_payroll_tables() -> None:
    migration_files = sorted(MIGRATIONS_VERSIONS_DIR.glob("*.py"))
    assert migration_files, "expected at least the baseline migration"
    for path in migration_files:
        source = path.read_text(encoding="utf-8")
        for match in CREATE_TABLE_PATTERN.finditer(source):
            table_name = match.group(1)
            assert not PAYROLL_TERM.search(_normalize(table_name)), (
                f"payroll-like table in {path.name}: {table_name}"
            )


def test_guard_regex_catches_known_payroll_names() -> None:
    for bad in ("pay_rates", "salary_band", "employee_wage", "tax_code", "bonus_hours", "rate"):
        assert PAYROLL_TERM.search(_normalize(bad)), bad
    for good in ("created_at", "updated_at", "converted_hours", "generated_by", "template"):
        assert not PAYROLL_TERM.search(_normalize(good)), good
