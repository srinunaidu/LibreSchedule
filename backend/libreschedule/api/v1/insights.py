# SPDX-License-Identifier: Apache-2.0
"""Insights & alerts endpoints (B24)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.api.v1.schemas import JobOut
from libreschedule.core.audit import write_audit
from libreschedule.core.jobs import enqueue_job, get_job_or_404, register_builtin_handlers
from libreschedule.models.insights import AlertRule
from libreschedule.models.notification import Notification
from libreschedule.services.insights import (
    ALERT_EVALUATE_KIND,
    alert_rules_audit_snapshot,
    create_alert_rule,
    delete_alert_rule,
    insight_overview,
    list_alert_rules,
    my_fairness,
    update_alert_rule,
)

router = APIRouter(tags=["insights"])


class InsightOverviewOut(BaseModel):
    date_from: str
    date_to: str
    generated_at: datetime
    scope: dict[str, Any]
    forecast_accuracy: dict[str, Any]
    demand_variability: dict[str, Any]
    fairness: dict[str, Any]
    trends: list[dict[str, Any]]


class MyFairnessOut(BaseModel):
    employee_id: int
    date_from: str
    date_to: str
    own: dict[str, Any]
    team_average: dict[str, Any] | None = None
    site_average: dict[str, Any] | None = None
    peer_counts: dict[str, int]


class AlertRuleIn(BaseModel):
    kind: str
    scope: dict[str, Any] = Field(default_factory=dict)
    threshold: float
    enabled: bool = True


class AlertRulePatch(BaseModel):
    kind: str | None = None
    scope: dict[str, Any] | None = None
    threshold: float | None = None
    enabled: bool | None = None


class AlertRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    scope: dict[str, Any]
    threshold: float
    enabled: bool
    updated_by: int | None = None
    updated_at: datetime | None = None

    @classmethod
    def from_rule(cls, rule: AlertRule) -> AlertRuleOut:
        return cls(
            id=int(rule.id),
            kind=str(rule.kind),
            scope=dict(rule.scope or {}),
            threshold=round(float(rule.threshold), 4),
            enabled=bool(rule.enabled),
            updated_by=rule.updated_by,
            updated_at=rule.updated_at,
        )


class AlertRuleListOut(BaseModel):
    items: list[AlertRuleOut]


class AlertNotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str | None = None
    body: str | None = None
    link: str | None = None
    payload: dict[str, Any] | None = None
    read_at: datetime | None = None
    created_at: datetime


class AlertFeedOut(BaseModel):
    items: list[AlertNotificationOut]
    unread_count: int


class AlertEvaluateIn(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    window_key: str | None = Field(default=None, max_length=128)


def _audit_rule(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type="alert_rule",
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


@router.get(
    "/insights/overview",
    operation_id="insights_overview",
    response_model=InsightOverviewOut,
    summary="Forecast accuracy, demand variability, fairness and trends",
    openapi_extra={"x-permission": "insights.read"},
)
def insights_overview(
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD"),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD"),
    site_id: int | None = Query(default=None, ge=1),
    team_id: int | None = Query(default=None, ge=1),
    _ctx: AuthContext = Depends(require_permission("insights.read")),
    db: OrmSession = Depends(get_db),
) -> InsightOverviewOut:
    return InsightOverviewOut.model_validate(
        insight_overview(
            db, date_from=date_from, date_to=date_to, site_id=site_id, team_id=team_id
        )
    )


@router.get(
    "/me/insights/fairness",
    operation_id="me_insights_fairness",
    response_model=MyFairnessOut,
    summary="My fairness statistics (owner-scoped)",
    openapi_extra={"x-permission": "insights.read_self"},
)
def me_insights_fairness(
    date_from: date | None = Query(default=None, description="Start date YYYY-MM-DD"),
    date_to: date | None = Query(default=None, description="End date YYYY-MM-DD"),
    ctx: AuthContext = Depends(require_permission("insights.read_self")),
    db: OrmSession = Depends(get_db),
) -> MyFairnessOut:
    return MyFairnessOut.model_validate(
        my_fairness(db, user=ctx.user, date_from=date_from, date_to=date_to)
    )


@router.get(
    "/insights/rules",
    operation_id="insights_rules_list",
    response_model=AlertRuleListOut,
    summary="List alert rules",
    openapi_extra={"x-permission": "insights.read"},
)
def insights_rules_list(
    _ctx: AuthContext = Depends(require_permission("insights.read")),
    db: OrmSession = Depends(get_db),
) -> AlertRuleListOut:
    return AlertRuleListOut(
        items=[AlertRuleOut.from_rule(r) for r in list_alert_rules(db)]
    )


@router.post(
    "/insights/rules",
    operation_id="insights_rules_create",
    response_model=AlertRuleOut,
    status_code=201,
    summary="Create an alert rule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "insights.configure"},
)
def insights_rules_create(
    payload: AlertRuleIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("insights.configure")),
    db: OrmSession = Depends(get_db),
) -> AlertRuleOut:
    rule = create_alert_rule(
        db,
        kind=payload.kind,
        scope=payload.scope,
        threshold=payload.threshold,
        enabled=payload.enabled,
        actor_user_id=ctx.user.id,
    )
    _audit_rule(
        db,
        ctx=ctx,
        req=req,
        action="alert_rule.create",
        resource_id=rule.id,
        before=None,
        after=alert_rules_audit_snapshot(rule),
    )
    db.commit()
    db.refresh(rule)
    return AlertRuleOut.from_rule(rule)


@router.patch(
    "/insights/rules/{rule_id}",
    operation_id="insights_rules_update",
    response_model=AlertRuleOut,
    summary="Update an alert rule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "insights.configure"},
)
def insights_rules_update(
    rule_id: int,
    payload: AlertRulePatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("insights.configure")),
    db: OrmSession = Depends(get_db),
) -> AlertRuleOut:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        from libreschedule.errors import ProblemError

        raise ProblemError(status=404, code="not_found", detail="Alert rule not found.")
    before = alert_rules_audit_snapshot(rule)
    changes = payload.model_dump(exclude_unset=True)
    if "scope" in changes and changes["scope"] is None:
        changes["scope"] = {}
    update_alert_rule(
        db, rule=rule, changes=changes, actor_user_id=ctx.user.id
    )
    _audit_rule(
        db,
        ctx=ctx,
        req=req,
        action="alert_rule.update",
        resource_id=rule.id,
        before=before,
        after=alert_rules_audit_snapshot(rule),
    )
    db.commit()
    db.refresh(rule)
    return AlertRuleOut.from_rule(rule)


@router.delete(
    "/insights/rules/{rule_id}",
    operation_id="insights_rules_delete",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an alert rule",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "insights.configure"},
)
def insights_rules_delete(
    rule_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("insights.configure")),
    db: OrmSession = Depends(get_db),
) -> Response:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        from libreschedule.errors import ProblemError

        raise ProblemError(status=404, code="not_found", detail="Alert rule not found.")
    before = alert_rules_audit_snapshot(rule)
    delete_alert_rule(db, rule=rule)
    _audit_rule(
        db,
        ctx=ctx,
        req=req,
        action="alert_rule.delete",
        resource_id=rule_id,
        before=before,
        after=None,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/insights/alerts",
    operation_id="insights_alerts_list",
    response_model=AlertFeedOut,
    summary="Recent alert notifications for the current user",
    openapi_extra={"x-permission": "insights.read"},
)
def insights_alerts_list(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission("insights.read")),
    db: OrmSession = Depends(get_db),
) -> AlertFeedOut:
    rows = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == ctx.user.id, Notification.kind == "alert")
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        ).all()
    )
    unread = int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == ctx.user.id,
                Notification.kind == "alert",
                Notification.read_at.is_(None),
            )
        )
        or 0
    )
    return AlertFeedOut(
        items=[AlertNotificationOut.model_validate(r) for r in rows],
        unread_count=unread,
    )


@router.post(
    "/insights/alerts/evaluate",
    operation_id="insights_alerts_evaluate",
    response_model=JobOut,
    status_code=202,
    summary="Enqueue an alerts evaluation job",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "insights.configure"},
)
def insights_alerts_evaluate(
    req: Request,
    payload: AlertEvaluateIn | None = None,
    ctx: AuthContext = Depends(require_permission("insights.configure")),
    db: OrmSession = Depends(get_db),
) -> JobOut:
    register_builtin_handlers()
    body = payload or AlertEvaluateIn()
    job_payload: dict[str, Any] = {}
    if body.date_from is not None:
        job_payload["date_from"] = body.date_from.isoformat()
    if body.date_to is not None:
        job_payload["date_to"] = body.date_to.isoformat()
    if body.window_key:
        job_payload["window_key"] = body.window_key
    job = enqueue_job(
        db,
        kind=ALERT_EVALUATE_KIND,
        payload=job_payload,
        scope_key="alerts:evaluate",
        created_by=ctx.user.id,
    )
    write_audit(
        db,
        action="alerts.evaluate.enqueue",
        resource_type="job",
        resource_id=job.id,
        before=None,
        after={"job_id": job.id, "kind": job.kind, "status": job.status},
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(get_job_or_404(db, job.id))
