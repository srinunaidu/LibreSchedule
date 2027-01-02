# SPDX-License-Identifier: Apache-2.0
"""Manager site/team scope resolution and enforcement (Phase 1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.errors import ProblemError
from libreschedule.models.auth import User
from libreschedule.models.manager_scope import ManagerScope
from libreschedule.models.org import Team
from libreschedule.models.workforce import Employee

MANAGER = "manager"


@dataclass(frozen=True)
class ManagerScopeInfo:
    restricted: bool
    site_ids: frozenset[int] = frozenset()
    team_ids: frozenset[int] = frozenset()
    explicit_site_ids: frozenset[int] = frozenset()


def get_manager_scope(db: OrmSession, user: User) -> ManagerScopeInfo:
    if user.role_code != MANAGER:
        return ManagerScopeInfo(restricted=False)
    rows = list(db.scalars(select(ManagerScope).where(ManagerScope.user_id == user.id)).all())
    if not rows:
        return ManagerScopeInfo(restricted=False)
    explicit_sites = {int(r.site_id) for r in rows if r.site_id is not None}
    team_ids = {int(r.team_id) for r in rows if r.team_id is not None}
    team_sites: set[int] = set()
    if team_ids:
        team_sites = {
            int(site_id)
            for site_id in db.scalars(select(Team.site_id).where(Team.id.in_(team_ids))).all()
        }
    return ManagerScopeInfo(
        restricted=True,
        site_ids=frozenset(explicit_sites | team_sites),
        team_ids=frozenset(team_ids),
        explicit_site_ids=frozenset(explicit_sites),
    )


def allowed_site_ids(db: OrmSession, user: User) -> set[int] | None:
    scope = get_manager_scope(db, user)
    return None if not scope.restricted else set(scope.site_ids)


def allowed_team_ids(db: OrmSession, user: User) -> set[int] | None:
    scope = get_manager_scope(db, user)
    if not scope.restricted or scope.explicit_site_ids:
        return None
    return set(scope.team_ids)


def ensure_site_access(db: OrmSession, user: User, site_id: int) -> None:
    scope = get_manager_scope(db, user)
    if scope.restricted and int(site_id) not in scope.site_ids:
        raise ProblemError(
            status=403,
            code="forbidden",
            detail="Manager is not scoped to this site.",
        )


def ensure_employee_access(db: OrmSession, user: User, employee: Employee) -> None:
    scope = get_manager_scope(db, user)
    if not scope.restricted:
        return
    if int(employee.site_id) not in scope.site_ids:
        raise ProblemError(
            status=403,
            code="forbidden",
            detail="Manager is not scoped to this employee's site.",
        )
    # Team-only scope restricts editing to the manager's teams; if the manager
    # has an explicit site scope, the whole site is in scope.
    if (
        not scope.explicit_site_ids
        and scope.team_ids
        and (employee.team_id is None or int(employee.team_id) not in scope.team_ids)
    ):
        raise ProblemError(
            status=403,
            code="forbidden",
            detail="Manager is not scoped to this employee's team.",
        )


def ensure_schedule_access(db: OrmSession, user: User, schedule: Any) -> None:
    ensure_site_access(db, user, int(schedule.site_id))


def get_user_scopes(db: OrmSession, user_id: int) -> tuple[list[int], list[int]]:
    rows = list(
        db.scalars(
            select(ManagerScope)
            .where(ManagerScope.user_id == user_id)
            .order_by(ManagerScope.id.asc())
        ).all()
    )
    site_ids = sorted({int(r.site_id) for r in rows if r.site_id is not None})
    team_ids = sorted({int(r.team_id) for r in rows if r.team_id is not None})
    return site_ids, team_ids


def set_user_scopes(
    db: OrmSession,
    *,
    user_id: int,
    site_ids: list[int],
    team_ids: list[int],
) -> tuple[list[int], list[int]]:
    from libreschedule.models.org import Site

    unique_sites = sorted(set(int(i) for i in site_ids))
    unique_teams = sorted(set(int(i) for i in team_ids))
    if unique_sites:
        found_sites = set(db.scalars(select(Site.id).where(Site.id.in_(unique_sites))).all())
        missing = [i for i in unique_sites if i not in found_sites]
        if missing:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=f"Unknown site_ids: {missing}",
                errors=[{"field": "site_ids", "code": "invalid"}],
            )
    if unique_teams:
        found_teams = set(db.scalars(select(Team.id).where(Team.id.in_(unique_teams))).all())
        missing_t = [i for i in unique_teams if i not in found_teams]
        if missing_t:
            raise ProblemError(
                status=422,
                code="validation_error",
                detail=f"Unknown team_ids: {missing_t}",
                errors=[{"field": "team_ids", "code": "invalid"}],
            )
    db.execute(delete(ManagerScope).where(ManagerScope.user_id == user_id))
    for sid in unique_sites:
        db.add(ManagerScope(user_id=user_id, site_id=sid))
    for tid in unique_teams:
        db.add(ManagerScope(user_id=user_id, team_id=tid))
    db.flush()
    return unique_sites, unique_teams
