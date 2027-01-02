# SPDX-License-Identifier: Apache-2.0
"""Aggregate v1 API router (mounted at ``/api/v1``)."""

from __future__ import annotations

from fastapi import APIRouter

from libreschedule.api.v1 import (
    admin,
    approvals,
    audit,
    auth,
    availability,
    backups,
    compliance,
    dashboard,
    demand,
    forecasts,
    holidays,
    imports,
    insights,
    job_schedules,
    jobs,
    me,
    notifications,
    org,
    reports,
    schedule_audit,
    schedule_editor,
    schedules,
    settings,
    setup,
    signup,
    swaps,
    system,
    time_off,
    users,
    workforce,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(audit.router)
api_router.include_router(signup.router)
api_router.include_router(jobs.router)
api_router.include_router(job_schedules.router)
api_router.include_router(org.router)
api_router.include_router(workforce.router)
api_router.include_router(holidays.router)
api_router.include_router(demand.router)
api_router.include_router(forecasts.router)
api_router.include_router(settings.router)
api_router.include_router(availability.router)
api_router.include_router(time_off.router)
api_router.include_router(schedules.router)
api_router.include_router(schedule_editor.router)
api_router.include_router(schedule_audit.router)
api_router.include_router(swaps.router)
api_router.include_router(approvals.router)
api_router.include_router(approvals.open_shifts_router)
api_router.include_router(notifications.router)
api_router.include_router(me.router)
api_router.include_router(reports.router)
api_router.include_router(insights.router)
api_router.include_router(dashboard.router)
api_router.include_router(setup.router)
api_router.include_router(setup.config_router)
api_router.include_router(backups.router)
api_router.include_router(system.router)
api_router.include_router(imports.router)
api_router.include_router(admin.router)
api_router.include_router(compliance.router)
api_router.include_router(admin.me_router)
