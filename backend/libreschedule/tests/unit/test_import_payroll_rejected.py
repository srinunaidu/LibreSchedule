# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

import pytest

from libreschedule.errors import ProblemError
from libreschedule.services.imports import parse_file


def test_payroll_columns_rejected_csv(tmp_path: Path) -> None:
    p = tmp_path / "bad.csv"
    p.write_text("employee_number,first_name,salary\nE1,A,100\n", encoding="utf-8")
    with pytest.raises(ProblemError) as ei:
        parse_file(p)
    assert ei.value.code == "payroll_columns_not_supported"


def test_payroll_rate_rejected_csv(tmp_path: Path) -> None:
    p = tmp_path / "bad.csv"
    p.write_text("employee_number,hourly_rate\nE1,10\n", encoding="utf-8")
    with pytest.raises(ProblemError) as ei:
        parse_file(p)
    assert ei.value.code == "payroll_columns_not_supported"
