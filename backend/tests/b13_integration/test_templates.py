# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from .helpers import login_admin, run_import

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"),
]


def test_b13_templates_round_trip_clean(client: TestClient) -> None:
    headers = login_admin(client)
    # dependency order with minimal valid rows
    cases = [
        ("sites", "site_code,name,timezone,address\nS1,Site 1,UTC,\n"),
        ("holidays", "site_code,date,name\nS1,2026-03-01,Founders Day\n"),
        ("job_roles", "role_code,name\nR1,Role 1\n"),
        ("skills", "skill_code,name\nSK1,Skill 1\n"),
        ("teams", "team_code,name,site_code\nT1,Team 1,S1\n"),
        (
            "shift_blocks",
            "block_code,name,site_code,start_time,end_time\nB1,Block 1,S1,08:00,16:00\n",
        ),
        (
            "shift_templates",
            "template_code,name,site_code,block_code,start_time,end_time,break_minutes,required_skill_code\n"
            "ST1,Template 1,S1,B1,08:00,16:00,30,SK1\n",
        ),
        (
            "shift_patterns",
            "pattern_code,name,site_code,team_code,cycle_weeks\nP1,Pattern 1,S1,T1,1\n",
        ),
        ("pattern_slots", "pattern_code,week_index,weekday,template_code\nP1,0,mon,ST1\n"),
        (
            "employees",
            "employee_number,first_name,last_name,email,site_code,team_code,role_code,employment_status,contracted_hours_per_week,max_hours_per_week,seniority_date,create_ess_account\nE1,A,One,,S1,T1,R1,active,40,40,,false\n",
        ),
        ("employee_skills", "employee_number,skill_code,level\nE1,SK1,1\n"),
        (
            "pattern_assignments",
            "employee_number,pattern_code,effective_from,effective_to\nE1,P1,2026-01-01,\n",
        ),
        (
            "availability",
            "employee_number,weekday,kind,start_time,end_time\nE1,mon,available,09:00,17:00\n",
        ),
        (
            "users",
            "email,role_code,employee_number,display_name\n"
            "analyst2@example.com,analyst,,Analyst Two\n",
        ),
    ]
    for import_type, csv_text in cases:
        b = run_import(
            client, headers, import_type=import_type, csv_text=csv_text, confirm_duplicate=True
        )
        assert b["status"] == "committed", (import_type, b.get("result"))
        # template download works
        r = client.get(f"/api/v1/imports/templates/{import_type}?format=csv")
        assert r.status_code == 200

    # time_off needs a type in DB
    from libreschedule.db import get_engine
    from libreschedule.models import TimeOffType
    from sqlalchemy.orm import Session as OrmSession

    with OrmSession(get_engine()) as db:
        db.add(TimeOffType(code="VAC", name="Vacation", counts_as_absence=True))
        db.commit()
    b = run_import(
        client,
        headers,
        import_type="time_off",
        csv_text="employee_number,type_code,start_date,end_date,partial_day\nE1,VAC,2026-02-01,2026-02-02,full\n",
        confirm_duplicate=True,
    )
    assert b["status"] == "committed", b.get("result")
    r = client.get("/api/v1/imports/templates/time_off?format=csv")
    assert r.status_code == 200
