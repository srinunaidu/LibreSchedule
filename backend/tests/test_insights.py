# SPDX-License-Identifier: Apache-2.0
"""B24 insights & alerts tests (AC-B24-1..3)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime, time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from libreschedule.api.v1 import auth as auth_module
from libreschedule.core.jobs import JobContext, get_handler, register_builtin_handlers
from libreschedule.core.security import hash_password
from libreschedule.db import get_engine
from libreschedule.models import (
    DemandHistory,
    Employee,
    EmploymentStatus,
    ForecastEvaluation,
    ForecastRun,
    Job,
    JobRole,
    Notification,
    Schedule,
    ScheduleAssignment,
    ScheduleStatus,
    ShiftBlock,
    ShiftTemplate,
    Site,
    SolverRun,
    Team,
    User,
)
from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration
requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

PASSWORD = "CorrectHorseBatteryStaple"
WEEK = "2099-01-05"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        with get_engine().begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE alert_rules, notifications, job_schedules, jobs, "
                    "schedule_change_requests, solver_runs, schedule_assignments, schedules, "
                    "forecast_evaluations, forecast_overrides, forecasts, forecast_runs, "
                    "demand_history, time_off_days, time_off_requests, time_off_types, "
                    "availability_overrides, availability_rules, pattern_assignments, "
                    "employee_skills, employees, shift_pattern_slots, shift_patterns, "
                    "shift_templates, shift_blocks, skills, job_roles, teams, sites, "
                    "audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE"
                )
            )
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limiters() -> Iterator[None]:
    auth_module._ip_limiter = None
    auth_module._account_limiter = None
    yield
    auth_module._ip_limiter = None
    auth_module._account_limiter = None


def _create_user(email: str, role: str, employee_id: int | None = None) -> int:
    with OrmSession(get_engine()) as db:
        user = User(
            email=email,
            display_name=email,
            password_hash=hash_password(PASSWORD),
            role_code=role,
            employee_id=employee_id,
            active=True,
            must_change_password=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)


def _login(client: TestClient, email: str) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _seed() -> dict[str, Any]:
    with OrmSession(get_engine()) as db:
        site = Site(code="S1", name="Site 1", timezone="UTC", address="Bengaluru")
        db.add(site)
        db.flush()
        team = Team(site_id=site.id, code="T1", name="Team 1")
        role = JobRole(code="OPS", name="Operations")
        db.add_all([team, role])
        db.flush()
        block = ShiftBlock(
            site_id=site.id,
            code="DAY",
            name="Day",
            window_start=time(6, 0),
            window_end=time(18, 0),
        )
        night_block = ShiftBlock(
            site_id=site.id,
            code="NIGHT",
            name="Night",
            window_start=time(18, 0),
            window_end=time(6, 0),
        )
        db.add_all([block, night_block])
        db.flush()
        day_tpl = ShiftTemplate(
            site_id=site.id,
            shift_block_id=block.id,
            code="D8",
            name="Day 8h",
            start_time="08:00",
            end_time="16:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=False,
        )
        night_tpl = ShiftTemplate(
            site_id=site.id,
            shift_block_id=night_block.id,
            code="N8",
            name="Night 8h",
            start_time="20:00",
            end_time="04:00",
            duration_minutes=480,
            break_minutes=0,
            crosses_midnight=True,
        )
        db.add_all([day_tpl, night_tpl])
        db.flush()
        emp_a = Employee(
            employee_number="E1",
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        emp_b = Employee(
            employee_number="E2",
            first_name="Grace",
            last_name="Hopper",
            email="grace@example.com",
            site_id=site.id,
            team_id=team.id,
            job_role_id=role.id,
            employment_status=EmploymentStatus.ACTIVE,
            contracted_hours_per_week=40,
            max_hours_per_week=40,
        )
        db.add_all([emp_a, emp_b])
        db.flush()
        # Forecast evaluations: MAE 1.5, WMAPE 21.43%, bias +0.5.
        run = ForecastRun(
            site_id=site.id,
            horizon_start=date(2099, 1, 1),
            horizon_end=date(2099, 1, 7),
            method="dow_trend",
            status="succeeded",
        )
        db.add(run)
        db.flush()
        db.add_all(
            [
                ForecastEvaluation(
                    run_id=run.id,
                    team_id=team.id,
                    job_role_id=role.id,
                    shift_block_id=block.id,
                    eval_date=date(2099, 1, 1),
                    predicted=10,
                    actual=8,
                    abs_error=2,
                ),
                ForecastEvaluation(
                    run_id=run.id,
                    team_id=team.id,
                    job_role_id=role.id,
                    shift_block_id=block.id,
                    eval_date=date(2099, 1, 2),
                    predicted=5,
                    actual=6,
                    abs_error=1,
                ),
            ]
        )
        # Demand series 10,20,30,40 => mean 25, stddev 11.18, slope +10.
        for i, v in enumerate([10, 20, 30, 40]):
            db.add(
                DemandHistory(
                    team_id=team.id,
                    job_role_id=role.id,
                    shift_block_id=block.id,
                    date=date(2099, 1, 1) + __import__("datetime").timedelta(days=i),
                    required_headcount=v,
                    source="manual",
                )
            )
        solver = SolverRun(
            site_id=site.id,
            week_start=date.fromisoformat(WEEK),
            status="succeeded",
            params={"team_id": team.id},
            solver_version="b17-cpsat-v1",
            stats={
                "fairness_spread": {
                    "weekends": 1.0,
                    "evenings_nights": 2.0,
                    "total_hours": 8.0,
                    "overtime": 0.0,
                },
                "stability_pct": 90.0,
            },
        )
        db.add(solver)
        db.flush()
        schedule = Schedule(
            site_id=site.id,
            week_start=date.fromisoformat(WEEK),
            version=1,
            status=ScheduleStatus.PUBLISHED,
            published_at=datetime.now(UTC),
            solver_run_id=solver.id,
        )
        db.add(schedule)
        db.flush()
        # Employee A: Mon+Sat day (16h, weekend 1, night 0); Employee B: Tue night (8h, night 1).
        db.add_all(
            [
                ScheduleAssignment(
                    schedule_id=schedule.id,
                    employee_id=emp_a.id,
                    shift_template_id=day_tpl.id,
                    date=date(2099, 1, 5),
                    source="manual",
                ),
                ScheduleAssignment(
                    schedule_id=schedule.id,
                    employee_id=emp_a.id,
                    shift_template_id=day_tpl.id,
                    date=date(2099, 1, 10),
                    source="manual",
                ),
                ScheduleAssignment(
                    schedule_id=schedule.id,
                    employee_id=emp_b.id,
                    shift_template_id=night_tpl.id,
                    date=date(2099, 1, 6),
                    source="manual",
                ),
                ScheduleAssignment(
                    schedule_id=schedule.id,
                    employee_id=None,
                    shift_template_id=day_tpl.id,
                    date=date(2099, 1, 7),
                    source="manual",
                ),
            ]
        )
        db.commit()
        return {
            "site_id": int(site.id),
            "team_id": int(team.id),
            "emp_a_id": int(emp_a.id),
            "emp_b_id": int(emp_b.id),
            "schedule_id": int(schedule.id),
        }


@requires_live_db
def test_insights_overview_fixture_metrics(client: TestClient) -> None:
    org = _seed()
    _create_user("admin@example.com", "admin")
    _login(client, "admin@example.com")

    r = client.get(
        "/api/v1/insights/overview",
        params={"date_from": "2099-01-01", "date_to": "2099-01-10"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    fc = body["forecast_accuracy"]
    assert fc["evaluations"] == 2
    assert fc["mae"] == 1.5
    assert fc["wmape"] == 21.43
    assert fc["bias"] == 0.5
    assert fc["wmape_trend"]["direction"] == "down"
    assert fc["by_site"][0]["site_id"] == org["site_id"]

    dem = body["demand_variability"]
    assert dem["points"] == 4
    assert dem["mean"] == 25.0
    assert dem["stddev"] == 11.18
    assert dem["trend_slope"] == 10.0
    assert dem["trend_direction"] == "up"
    assert dem["change_pct"] == 300.0
    assert len(dem["series"]) == 4

    fair = body["fairness"]
    assert fair["employees"] == 2
    assert fair["hours_spread"] == 8.0
    assert fair["weekend_shift_spread"] == 1.0
    assert fair["night_shift_spread"] == 1.0
    assert fair["overtime_hours_spread"] == 0.0
    assert fair["solver"]["runs"] == 1
    assert fair["solver"]["fairness_spread"]["weekends"] == 1.0
    assert fair["solver"]["stability_pct"] == 90.0
    assert fair["by_site"][0]["site_id"] == org["site_id"]

    trend_metrics = {t["metric"]: t for t in body["trends"]}
    assert trend_metrics["demand_headcount"]["direction"] == "up"
    assert trend_metrics["forecast_wmape"]["direction"] == "down"

    # Scope filter and invalid range.
    r = client.get(
        "/api/v1/insights/overview",
        params={
            "date_from": "2099-01-01",
            "date_to": "2099-01-10",
            "site_id": org["site_id"],
            "team_id": org["team_id"],
        },
    )
    assert r.status_code == 200
    r = client.get(
        "/api/v1/insights/overview",
        params={"date_from": "2099-01-08", "date_to": "2099-01-01"},
    )
    assert r.status_code == 400


@requires_live_db
def test_alert_rules_crud_evaluate_dedupe_and_notifications(client: TestClient) -> None:
    org = _seed()
    admin_id = _create_user("admin@example.com", "admin")
    analyst_id = _create_user("analyst@example.com", "analyst")
    ess_id = _create_user("ess@example.com", "ess", org["emp_a_id"])
    _login(client, "admin@example.com")
    csrf = _csrf(client)

    body = {
        "kind": "forecast_wmape_above",
        "scope": {"site_id": org["site_id"]},
        "threshold": 10,
        "enabled": True,
    }
    r = client.post("/api/v1/insights/rules", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201, r.text
    rule = r.json()
    assert rule["kind"] == "forecast_wmape_above"
    assert rule["threshold"] == 10.0
    rule_id = rule["id"]

    # Duplicate kind+scope rejected.
    r = client.post("/api/v1/insights/rules", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409, r.text

    r = client.get("/api/v1/insights/rules")
    assert r.status_code == 200 and len(r.json()["items"]) == 1
    r = client.patch(
        f"/api/v1/insights/rules/{rule_id}",
        json={"threshold": 5, "enabled": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200 and r.json()["threshold"] == 5.0

    # Add a second rule: open shifts above 0 should also trigger.
    r = client.post(
        "/api/v1/insights/rules",
        json={
            "kind": "open_shifts_above",
            "scope": {"site_id": org["site_id"]},
            "threshold": 0,
            "enabled": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201, r.text

    register_builtin_handlers()
    payload = {"date_from": "2099-01-01", "date_to": "2099-01-07", "window_key": "fixture-window"}
    with OrmSession(get_engine()) as db:
        job = Job(
            kind="alerts.evaluate",
            payload=payload,
            status="running",
            created_by=admin_id,
        )
        db.add(job)
        db.commit()
        handler = get_handler("alerts.evaluate")
        assert handler is not None
        result = handler(JobContext(db=db, job=job, worker_id="test"), job)
        db.commit()
    assert result is not None
    assert result["rules_evaluated"] == 2
    assert len(result["triggered"]) == 2
    assert result["notifications_created"] == 4  # 2 rules x (admin + analyst)
    assert analyst_id != admin_id and ess_id != admin_id

    with OrmSession(get_engine()) as db:
        admin_notifs = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == admin_id, Notification.kind == "alert"
                )
            ).all()
        )
        analyst_notifs = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == analyst_id, Notification.kind == "alert"
                )
            ).all()
        )
        ess_notifs = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == ess_id, Notification.kind == "alert"
                )
            ).all()
        )
        assert len(admin_notifs) == 2 and len(analyst_notifs) == 2 and len(ess_notifs) == 0
        assert all(n.link == "/insights" for n in admin_notifs)
        assert all((n.payload or {}).get("dedupe_key") for n in admin_notifs)

        # Same-data rerun creates no new notifications.
        job2 = Job(
            kind="alerts.evaluate",
            payload=payload,
            status="running",
            created_by=admin_id,
        )
        db.add(job2)
        db.commit()
        handler = get_handler("alerts.evaluate")
        assert handler is not None
        result2 = handler(JobContext(db=db, job=job2, worker_id="test"), job2)
        db.commit()
        assert result2 is not None and result2["notifications_created"] == 0
        assert result2["triggered"] == []

    r = client.get("/api/v1/insights/alerts")
    assert r.status_code == 200
    feed = r.json()
    assert feed["unread_count"] == 2
    assert len(feed["items"]) == 2

    # API enqueue endpoint creates a job, then delete a rule.
    r = client.post(
        "/api/v1/insights/alerts/evaluate",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 202, r.text
    assert r.json()["kind"] == "alerts.evaluate"
    r = client.delete(f"/api/v1/insights/rules/{rule_id}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    assert client.get("/api/v1/insights/rules").json()["items"].__len__() == 1


@requires_live_db
def test_insights_rbac_and_me_fairness_owner_scoped(client: TestClient) -> None:
    org = _seed()
    _create_user("ess@example.com", "ess", org["emp_a_id"])
    _create_user("other@example.com", "ess", org["emp_b_id"])
    _login(client, "ess@example.com")
    csrf = _csrf(client)

    # ESS denied admin/analyst insight surfaces and alert configuration.
    assert client.get("/api/v1/insights/overview").status_code == 403
    assert client.get("/api/v1/insights/rules").status_code == 403
    assert client.get("/api/v1/insights/alerts").status_code == 403
    r = client.post(
        "/api/v1/insights/rules",
        json={"kind": "open_shifts_above", "scope": {}, "threshold": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 403

    # Own fairness is owner-scoped; trying to pass another employee_id id is ignored.
    r = client.get(
        "/api/v1/me/insights/fairness",
        params={
            "date_from": "2099-01-01",
            "date_to": "2099-01-10",
            "employee_id": org["emp_b_id"],
        },
    )
    assert r.status_code == 200, r.text
    own = r.json()
    assert own["employee_id"] == org["emp_a_id"]
    assert own["own"]["hours"] == 16.0
    assert own["own"]["weekend_shifts"] == 1
    assert own["own"]["night_shifts"] == 0
    assert own["team_average"] is not None
    assert own["site_average"] is not None
    assert own["peer_counts"]["team"] == 2

    # Analyst can read + configure and gets overview.
    _create_user("analyst@example.com", "analyst")
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    _login(client, "analyst@example.com")
    assert client.get("/api/v1/insights/overview").status_code == 200
    acsrf = _csrf(client)
    r = client.post(
        "/api/v1/insights/rules",
        json={"kind": "open_shifts_above", "scope": {}, "threshold": 1},
        headers={"X-CSRF-Token": acsrf},
    )
    assert r.status_code == 201, r.text
