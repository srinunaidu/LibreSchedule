# SPDX-License-Identifier: Apache-2.0
"""Workforce registry endpoints (B06)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from libreschedule.api.v1.deps_auth import (
    AuthContext,
    client_ip,
    client_user_agent,
    get_db,
    request_id,
)
from libreschedule.api.v1.deps_rbac import require_csrf, require_permission
from libreschedule.core.audit import write_audit
from libreschedule.core.pagination import page_response, parse_pagination
from libreschedule.errors import ProblemError
from libreschedule.models.org import ShiftPattern, Skill
from libreschedule.models.workforce import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    PatternAssignment,
)
from libreschedule.services.workforce import (
    ensure_employee,
    ensure_employee_refs,
    find_overlapping_assignment,
    validate_employee_hours,
    validate_employment_status,
    validate_pattern_assignment,
)

router = APIRouter(tags=["workforce"])


# ---------- schemas ----------


class EmployeeIn(BaseModel):
    employee_number: str = Field(min_length=1, max_length=64)
    first_name: str = Field(min_length=1, max_length=255)
    last_name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    site_id: int
    team_id: int | None = None
    job_role_id: int
    employment_status: str
    contracted_hours_per_week: Decimal = Field(gt=0, le=168)
    max_hours_per_week: Decimal = Field(gt=0, le=168)
    seniority_date: date | None = None


class EmployeePatch(BaseModel):
    employee_number: str | None = Field(default=None, min_length=1, max_length=64)
    first_name: str | None = Field(default=None, min_length=1, max_length=255)
    last_name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    site_id: int | None = None
    team_id: int | None = None
    job_role_id: int | None = None
    employment_status: str | None = None
    contracted_hours_per_week: Decimal | None = Field(default=None, gt=0, le=168)
    max_hours_per_week: Decimal | None = Field(default=None, gt=0, le=168)
    seniority_date: date | None = None


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_number: str
    first_name: str
    last_name: str
    email: str | None
    site_id: int
    team_id: int | None
    job_role_id: int
    employment_status: str
    contracted_hours_per_week: Decimal
    max_hours_per_week: Decimal
    seniority_date: date | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EmployeeDetailOut(EmployeeOut):
    skills: list[EmployeeSkillOut] = []


class EmployeeSkillIn(BaseModel):
    level: int | None = Field(default=None, ge=0, le=32767)


class EmployeeSkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    employee_id: int
    skill_id: int
    level: int | None


class PatternAssignmentIn(BaseModel):
    employee_id: int
    pattern_id: int
    effective_from: date
    effective_to: date | None = None


class PatternAssignmentPatch(BaseModel):
    pattern_id: int | None = None
    effective_from: date | None = None
    effective_to: date | None = None


class PatternAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    pattern_id: int
    effective_from: date
    effective_to: date | None
    created_by: int | None
    created_at: datetime


class BulkAssignItem(BaseModel):
    employee_id: int


class BulkAssignIn(BaseModel):
    pattern_id: int
    effective_from: date
    effective_to: date | None = None
    employee_ids: list[int] = Field(min_length=1, max_length=1000)


class BulkAssignOut(BaseModel):
    count: int
    assignment_ids: list[int]


# ---------- helpers ----------


def _snapshot(obj: Any, fields: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in fields:
        v = getattr(obj, f)
        if isinstance(v, (datetime, date)):
            out[f] = v.isoformat()
        elif isinstance(v, Decimal):
            out[f] = str(v)
        elif isinstance(v, EmploymentStatus):
            out[f] = v.value
        else:
            out[f] = v
    return out


def _audit(
    db: OrmSession,
    *,
    ctx: AuthContext,
    req: Request,
    action: str,
    resource_type: str,
    resource_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    write_audit(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before=before,
        after=after,
        actor_user_id=ctx.user.id,
        actor_role=ctx.user.role_code,
        ip=client_ip(req),
        user_agent=client_user_agent(req),
        request_id=request_id(req),
    )


EMP_FIELDS = [
    "id",
    "employee_number",
    "first_name",
    "last_name",
    "email",
    "site_id",
    "team_id",
    "job_role_id",
    "employment_status",
    "contracted_hours_per_week",
    "max_hours_per_week",
    "seniority_date",
    "archived_at",
]


def _emp_snapshot(e: Employee) -> dict[str, Any]:
    return _snapshot(e, EMP_FIELDS)


def _norm_email(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


def _ensure_not_archived_employee(emp: Employee) -> None:
    # no-op helper placeholder (archived employees are readable)
    return None


def _employee_integrity(err: IntegrityError) -> ProblemError:
    msg = str(getattr(err, "orig", err)).lower()
    if "uq_employees_employee_number" in msg or ("employee_number" in msg and "unique" in msg):
        return ProblemError(
            status=409,
            code="conflict",
            detail="Employee number already exists.",
            errors=[{"field": "employee_number", "code": "conflict"}],
        )
    if (
        "uq_employees_email_lower" in msg
        or ("lower(email" in msg and "unique" in msg)
        or ("email" in msg and "unique" in msg)
    ):
        return ProblemError(
            status=409,
            code="conflict",
            detail="Employee email already exists.",
            errors=[{"field": "email", "code": "conflict"}],
        )
    if "ck_employees_hours_bounds" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Invalid hours bounds.",
            errors=[{"field": "contracted_hours_per_week", "code": "invalid_hours_bounds"}],
        )
    if "fk_employees_" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Referenced record does not exist.",
            errors=[{"code": "unknown_reference"}],
        )
    return ProblemError(status=409, code="conflict", detail="Employee constraint violation.")


def _assignment_integrity(err: IntegrityError) -> ProblemError:
    msg = str(getattr(err, "orig", err)).lower()
    if "ck_pattern_assignments_effective_range" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="effective_from must be <= effective_to",
            errors=[{"field": "effective_to", "code": "invalid_effective_range"}],
        )
    if "fk_pattern_assignments_" in msg:
        return ProblemError(
            status=422,
            code="validation_error",
            detail="Referenced record does not exist.",
            errors=[{"code": "unknown_reference"}],
        )
    return ProblemError(
        status=409, code="conflict", detail="Pattern assignment constraint violation."
    )


def _load_employee(db: OrmSession, employee_id: int) -> Employee:
    return ensure_employee(db, employee_id)


# ---------- employees ----------


@router.get(
    "/employees",
    operation_id="employees_list",
    summary="List employees",
    openapi_extra={"x-permission": "employees.read"},
)
def list_employees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    q: str | None = Query(default=None),
    site_id: int | None = Query(default=None),
    team_id: int | None = Query(default=None),
    job_role_id: int | None = Query(default=None),
    employment_status: str | None = Query(default=None),
    archived: bool = Query(default=False),
    _ctx: AuthContext = Depends(require_permission("employees.read")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(Employee)
    if archived:
        stmt = stmt.where(Employee.archived_at.is_not(None))
    else:
        stmt = stmt.where(Employee.archived_at.is_(None))
    if site_id is not None:
        stmt = stmt.where(Employee.site_id == site_id)
    if team_id is not None:
        stmt = stmt.where(Employee.team_id == team_id)
    if job_role_id is not None:
        stmt = stmt.where(Employee.job_role_id == job_role_id)
    if employment_status is not None:
        validate_employment_status(employment_status)
        stmt = stmt.where(Employee.employment_status == EmploymentStatus(employment_status))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Employee.employee_number).like(like),
                func.lower(Employee.first_name).like(like),
                func.lower(Employee.last_name).like(like),
                func.lower(func.coalesce(Employee.email, "")).like(like),
            )
        )
    paging = parse_pagination(page=page, page_size=page_size)
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    items = list(
        db.scalars(
            stmt.order_by(Employee.last_name, Employee.first_name, Employee.id)
            .offset(paging.offset)
            .limit(paging.page_size)
        ).all()
    )
    return page_response([EmployeeOut.model_validate(x).model_dump() for x in items], total, paging)


@router.post(
    "/employees",
    operation_id="employees_create",
    summary="Create employee",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employees.create"},
)
def create_employee(
    payload: EmployeeIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employees.create")),
    db: OrmSession = Depends(get_db),
) -> EmployeeOut:
    status = validate_employment_status(payload.employment_status)
    validate_employee_hours(
        contracted=payload.contracted_hours_per_week, maximum=payload.max_hours_per_week
    )
    ensure_employee_refs(
        db=db, site_id=payload.site_id, team_id=payload.team_id, job_role_id=payload.job_role_id
    )
    obj = Employee(
        employee_number=payload.employee_number.strip(),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        email=_norm_email(payload.email),
        site_id=payload.site_id,
        team_id=payload.team_id,
        job_role_id=payload.job_role_id,
        employment_status=status,
        contracted_hours_per_week=payload.contracted_hours_per_week,
        max_hours_per_week=payload.max_hours_per_week,
        seniority_date=payload.seniority_date,
    )
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _employee_integrity(err) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee.create",
        resource_type="employee",
        resource_id=obj.id,
        before=None,
        after=_emp_snapshot(obj),
    )
    db.flush()
    return EmployeeOut.model_validate(obj)


def _employee_detail(db: OrmSession, obj: Employee) -> EmployeeDetailOut:
    skills = list(
        db.scalars(
            select(EmployeeSkill)
            .where(EmployeeSkill.employee_id == obj.id)
            .order_by(EmployeeSkill.skill_id)
        ).all()
    )
    data = EmployeeOut.model_validate(obj).model_dump()
    data["skills"] = [EmployeeSkillOut.model_validate(s).model_dump() for s in skills]
    return EmployeeDetailOut.model_validate(data)


@router.get(
    "/employees/{employee_id}",
    operation_id="employees_get",
    summary="Get employee",
    openapi_extra={"x-permission": "employees.read"},
)
def get_employee(
    employee_id: int,
    _ctx: AuthContext = Depends(require_permission("employees.read")),
    db: OrmSession = Depends(get_db),
) -> EmployeeDetailOut:
    return _employee_detail(db, _load_employee(db, employee_id))


@router.patch(
    "/employees/{employee_id}",
    operation_id="employees_update",
    summary="Update employee",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employees.update"},
)
def update_employee(
    employee_id: int,
    payload: EmployeePatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employees.update")),
    db: OrmSession = Depends(get_db),
) -> EmployeeOut:
    obj = _load_employee(db, employee_id)
    before = _emp_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)

    next_site_id = data.get("site_id", obj.site_id)
    next_team_id = data.get("team_id", obj.team_id)
    next_role_id = data.get("job_role_id", obj.job_role_id)
    # validate refs when relevant fields change
    if any(k in data for k in ("site_id", "team_id", "job_role_id")):
        ensure_employee_refs(
            db=db, site_id=next_site_id, team_id=next_team_id, job_role_id=next_role_id
        )
    else:
        # still ensure existing team/site consistency (no-op normally)
        ensure_employee_refs(
            db=db, site_id=obj.site_id, team_id=obj.team_id, job_role_id=obj.job_role_id
        )

    if "employment_status" in data and data["employment_status"] is not None:
        obj.employment_status = validate_employment_status(data["employment_status"])
    if "employee_number" in data and data["employee_number"] is not None:
        obj.employee_number = data["employee_number"].strip()
    if "first_name" in data and data["first_name"] is not None:
        obj.first_name = data["first_name"].strip()
    if "last_name" in data and data["last_name"] is not None:
        obj.last_name = data["last_name"].strip()
    if "email" in data:
        obj.email = _norm_email(data["email"])
    if "site_id" in data and data["site_id"] is not None:
        obj.site_id = data["site_id"]
    if "team_id" in data:
        obj.team_id = data["team_id"]
    if "job_role_id" in data and data["job_role_id"] is not None:
        obj.job_role_id = data["job_role_id"]
    if "contracted_hours_per_week" in data and data["contracted_hours_per_week"] is not None:
        obj.contracted_hours_per_week = data["contracted_hours_per_week"]
    if "max_hours_per_week" in data and data["max_hours_per_week"] is not None:
        obj.max_hours_per_week = data["max_hours_per_week"]
    if "seniority_date" in data:
        obj.seniority_date = data["seniority_date"]

    validate_employee_hours(
        contracted=obj.contracted_hours_per_week, maximum=obj.max_hours_per_week
    )

    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _employee_integrity(err) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee.update",
        resource_type="employee",
        resource_id=obj.id,
        before=before,
        after=_emp_snapshot(obj),
    )
    db.flush()
    return EmployeeOut.model_validate(obj)


@router.post(
    "/employees/{employee_id}/archive",
    operation_id="employees_archive",
    summary="Archive employee",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employees.archive"},
)
def archive_employee(
    employee_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employees.archive")),
    db: OrmSession = Depends(get_db),
) -> EmployeeOut:
    obj = _load_employee(db, employee_id)
    before = _emp_snapshot(obj)
    if obj.archived_at is None:
        obj.archived_at = datetime.now(UTC)
        db.flush()
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="org.employee.archive",
            resource_type="employee",
            resource_id=obj.id,
            before=before,
            after=_emp_snapshot(obj),
        )
        db.flush()
    return EmployeeOut.model_validate(obj)


@router.post(
    "/employees/{employee_id}/restore",
    operation_id="employees_restore",
    summary="Restore employee",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employees.archive"},
)
def restore_employee(
    employee_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employees.archive")),
    db: OrmSession = Depends(get_db),
) -> EmployeeOut:
    obj = _load_employee(db, employee_id)
    before = _emp_snapshot(obj)
    if obj.archived_at is not None:
        obj.archived_at = None
        db.flush()
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="org.employee.restore",
            resource_type="employee",
            resource_id=obj.id,
            before=before,
            after=_emp_snapshot(obj),
        )
        db.flush()
    return EmployeeOut.model_validate(obj)


@router.delete(
    "/employees/{employee_id}",
    operation_id="employees_delete",
    summary="Delete employee (unreferenced only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employees.delete"},
)
def delete_employee(
    employee_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employees.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    obj = _load_employee(db, employee_id)
    before = _emp_snapshot(obj)

    # block when referenced
    from libreschedule.models.auth import User

    refs: list[str] = []
    skill_count = int(
        db.scalar(
            select(func.count())
            .select_from(EmployeeSkill)
            .where(EmployeeSkill.employee_id == obj.id)
        )
        or 0
    )
    if skill_count:
        refs.append("employee_skills")
    pa_count = int(
        db.scalar(
            select(func.count())
            .select_from(PatternAssignment)
            .where(PatternAssignment.employee_id == obj.id)
        )
        or 0
    )
    if pa_count:
        refs.append("pattern_assignments")
    user_count = int(
        db.scalar(select(func.count()).select_from(User).where(User.employee_id == obj.id)) or 0
    )
    if user_count:
        refs.append("users")
    # future refs: schedules/time_off/attendance etc. tables may not exist yet; ignore.

    if refs:
        raise ProblemError(
            status=409,
            code="conflict",
            detail=f"Employee is referenced by: {', '.join(refs)}",
            errors=[{"code": "conflict", "references": refs}],
        )

    db.delete(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409, code="conflict", detail="Employee is referenced and cannot be deleted."
        ) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee.delete",
        resource_type="employee",
        resource_id=employee_id,
        before=before,
        after=None,
    )
    db.flush()
    return {"deleted": True, "id": employee_id}


# ---------- employee skills ----------


@router.get(
    "/employees/{employee_id}/skills",
    operation_id="employee_skills_list",
    summary="List employee skills",
    openapi_extra={"x-permission": "employee_skills.read"},
)
def list_employee_skills(
    employee_id: int,
    _ctx: AuthContext = Depends(require_permission("employee_skills.read")),
    db: OrmSession = Depends(get_db),
) -> list[EmployeeSkillOut]:
    _load_employee(db, employee_id)
    rows = list(
        db.scalars(
            select(EmployeeSkill)
            .where(EmployeeSkill.employee_id == employee_id)
            .order_by(EmployeeSkill.skill_id)
        ).all()
    )
    return [EmployeeSkillOut.model_validate(r) for r in rows]


@router.post(
    "/employees/{employee_id}/skills/{skill_id}",
    operation_id="employee_skills_create",
    summary="Add employee skill",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employee_skills.create"},
)
def create_employee_skill(
    employee_id: int,
    skill_id: int,
    payload: EmployeeSkillIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employee_skills.create")),
    db: OrmSession = Depends(get_db),
) -> EmployeeSkillOut:
    _load_employee(db, employee_id)
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown skill_id",
            errors=[{"field": "skill_id", "code": "unknown_reference"}],
        )
    existing = db.get(EmployeeSkill, {"employee_id": employee_id, "skill_id": skill_id})
    if existing is not None:
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Employee skill already exists.",
            errors=[{"code": "conflict"}],
        )
    obj = EmployeeSkill(employee_id=employee_id, skill_id=skill_id, level=payload.level)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Employee skill already exists.",
            errors=[{"code": "conflict"}],
        ) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee_skill.create",
        resource_type="employee_skill",
        resource_id=employee_id,
        before=None,
        after={"employee_id": employee_id, "skill_id": skill_id, "level": payload.level},
    )
    db.flush()
    return EmployeeSkillOut.model_validate(obj)


@router.put(
    "/employees/{employee_id}/skills/{skill_id}",
    operation_id="employee_skills_upsert",
    summary="Add or update employee skill",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employee_skills.create"},
)
def upsert_employee_skill(
    employee_id: int,
    skill_id: int,
    payload: EmployeeSkillIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employee_skills.create")),
    db: OrmSession = Depends(get_db),
) -> EmployeeSkillOut:
    _load_employee(db, employee_id)
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown skill_id",
            errors=[{"field": "skill_id", "code": "unknown_reference"}],
        )
    existing = db.get(EmployeeSkill, {"employee_id": employee_id, "skill_id": skill_id})
    if existing is None:
        obj = EmployeeSkill(employee_id=employee_id, skill_id=skill_id, level=payload.level)
        db.add(obj)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            # race/duplicate
            raise ProblemError(
                status=409,
                code="conflict",
                detail="Employee skill already exists.",
                errors=[{"code": "conflict"}],
            ) from None
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="org.employee_skill.create",
            resource_type="employee_skill",
            resource_id=employee_id,
            before=None,
            after={"employee_id": employee_id, "skill_id": skill_id, "level": payload.level},
        )
        db.flush()
        return EmployeeSkillOut.model_validate(obj)
    # update
    before = {"employee_id": employee_id, "skill_id": skill_id, "level": existing.level}
    existing.level = payload.level
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee_skill.update",
        resource_type="employee_skill",
        resource_id=employee_id,
        before=before,
        after={"employee_id": employee_id, "skill_id": skill_id, "level": payload.level},
    )
    db.flush()
    return EmployeeSkillOut.model_validate(existing)


@router.delete(
    "/employees/{employee_id}/skills/{skill_id}",
    operation_id="employee_skills_delete",
    summary="Remove employee skill",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "employee_skills.delete"},
)
def delete_employee_skill(
    employee_id: int,
    skill_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("employee_skills.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    _load_employee(db, employee_id)
    existing = db.get(EmployeeSkill, {"employee_id": employee_id, "skill_id": skill_id})
    if existing is None:
        raise ProblemError(status=404, code="not_found", detail="Employee skill not found.")
    before = {"employee_id": employee_id, "skill_id": skill_id, "level": existing.level}
    db.delete(existing)
    db.flush()
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.employee_skill.delete",
        resource_type="employee_skill",
        resource_id=employee_id,
        before=before,
        after=None,
    )
    db.flush()
    return {"deleted": True, "employee_id": employee_id, "skill_id": skill_id}


# ---------- pattern assignments ----------


def _pa_snapshot(pa: PatternAssignment) -> dict[str, Any]:
    return _snapshot(
        pa, ["id", "employee_id", "pattern_id", "effective_from", "effective_to", "created_by"]
    )


@router.get(
    "/employees/{employee_id}/pattern-assignments",
    operation_id="pattern_assignments_list",
    summary="List employee pattern assignments",
    openapi_extra={"x-permission": "pattern_assignments.read"},
)
def list_pattern_assignments(
    employee_id: int,
    _ctx: AuthContext = Depends(require_permission("pattern_assignments.read")),
    db: OrmSession = Depends(get_db),
) -> list[PatternAssignmentOut]:
    _load_employee(db, employee_id)
    rows = list(
        db.scalars(
            select(PatternAssignment)
            .where(PatternAssignment.employee_id == employee_id)
            .order_by(PatternAssignment.effective_from.desc(), PatternAssignment.id.desc())
        ).all()
    )
    return [PatternAssignmentOut.model_validate(r) for r in rows]


@router.post(
    "/pattern-assignments",
    operation_id="pattern_assignments_create",
    summary="Create pattern assignment",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "pattern_assignments.create"},
)
def create_pattern_assignment(
    payload: PatternAssignmentIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("pattern_assignments.create")),
    db: OrmSession = Depends(get_db),
) -> PatternAssignmentOut:
    emp = _load_employee(db, payload.employee_id)
    validate_pattern_assignment(
        db=db,
        employee=emp,
        pattern_id=payload.pattern_id,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
    )
    obj = PatternAssignment(
        employee_id=payload.employee_id,
        pattern_id=payload.pattern_id,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        created_by=ctx.user.id,
    )
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _assignment_integrity(err) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.pattern_assignment.create",
        resource_type="pattern_assignment",
        resource_id=obj.id,
        before=None,
        after=_pa_snapshot(obj),
    )
    db.flush()
    return PatternAssignmentOut.model_validate(obj)


@router.post(
    "/pattern-assignments/bulk",
    operation_id="pattern_assignments_bulk_create",
    summary="Bulk assign pattern to employees (atomic)",
    status_code=201,
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "pattern_assignments.create"},
)
def bulk_create_pattern_assignments(
    payload: BulkAssignIn,
    req: Request,
    ctx: AuthContext = Depends(require_permission("pattern_assignments.create")),
    db: OrmSession = Depends(get_db),
) -> BulkAssignOut:
    # validate pattern once
    pattern = db.get(ShiftPattern, payload.pattern_id)
    if pattern is None:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="Unknown pattern_id",
            errors=[{"field": "pattern_id", "code": "unknown_reference"}],
        )
    if payload.effective_to is not None and payload.effective_from > payload.effective_to:
        raise ProblemError(
            status=422,
            code="validation_error",
            detail="effective_from must be <= effective_to",
            errors=[{"field": "effective_to", "code": "invalid_effective_range"}],
        )

    errors: list[dict[str, Any]] = []
    seen: set[int] = set()
    employees: list[Employee] = []
    for eid in payload.employee_ids:
        if eid in seen:
            errors.append(
                {
                    "employee_id": eid,
                    "code": "duplicate_employee_id",
                    "message": "Employee id duplicated in request",
                }
            )
            continue
        seen.add(eid)
        emp = db.get(Employee, eid)
        if emp is None:
            errors.append(
                {"employee_id": eid, "code": "not_found", "message": "Employee not found"}
            )
            continue
        if pattern.site_id != emp.site_id:
            errors.append(
                {
                    "employee_id": eid,
                    "code": "site_mismatch",
                    "message": "pattern belongs to a different site",
                }
            )
            continue
        overlap = find_overlapping_assignment(
            db=db,
            employee_id=eid,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
        )
        if overlap is not None:
            errors.append(
                {
                    "employee_id": eid,
                    "code": "pattern_assignment_overlap",
                    "message": "Pattern assignment overlaps an existing assignment",
                    "conflicting_assignment_id": overlap.assignment_id,
                    "conflicting_effective_from": overlap.effective_from.isoformat(),
                    "conflicting_effective_to": overlap.effective_to.isoformat()
                    if overlap.effective_to
                    else None,
                }
            )
            continue
        employees.append(emp)

    # overlaps within the batch: duplicate employee ids handled above
    if errors:
        has_overlap = any(e["code"] == "pattern_assignment_overlap" for e in errors)
        raise ProblemError(
            status=409 if has_overlap else 422,
            code="pattern_assignment_overlap" if has_overlap else "validation_error",
            detail="Bulk pattern assignment validation failed",
            errors=errors,
        )

    created: list[PatternAssignment] = []
    for emp in employees:
        obj = PatternAssignment(
            employee_id=emp.id,
            pattern_id=payload.pattern_id,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            created_by=ctx.user.id,
        )
        db.add(obj)
        created.append(obj)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _assignment_integrity(err) from None

    for obj in created:
        _audit(
            db,
            ctx=ctx,
            req=req,
            action="org.pattern_assignment.create",
            resource_type="pattern_assignment",
            resource_id=obj.id,
            before=None,
            after=_pa_snapshot(obj),
        )
    # bulk summary audit
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.pattern_assignment.bulk_create",
        resource_type="pattern_assignment",
        resource_id=None,
        before=None,
        after={
            "pattern_id": payload.pattern_id,
            "effective_from": payload.effective_from.isoformat(),
            "effective_to": payload.effective_to.isoformat() if payload.effective_to else None,
            "employee_ids": [e.id for e in employees],
            "count": len(created),
        },
    )
    db.flush()
    return BulkAssignOut(count=len(created), assignment_ids=[o.id for o in created])


@router.patch(
    "/pattern-assignments/{assignment_id}",
    operation_id="pattern_assignments_update",
    summary="Update pattern assignment (end-date / replace)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "pattern_assignments.update"},
)
def update_pattern_assignment(
    assignment_id: int,
    payload: PatternAssignmentPatch,
    req: Request,
    ctx: AuthContext = Depends(require_permission("pattern_assignments.update")),
    db: OrmSession = Depends(get_db),
) -> PatternAssignmentOut:
    obj = db.get(PatternAssignment, assignment_id)
    if obj is None:
        raise ProblemError(status=404, code="not_found", detail="Pattern assignment not found.")
    before = _pa_snapshot(obj)
    data = payload.model_dump(exclude_unset=True)

    new_pattern_id = data.get("pattern_id", obj.pattern_id)
    new_from = data.get("effective_from", obj.effective_from)
    new_to = (
        data.get("effective_to", obj.effective_to) if "effective_to" in data else obj.effective_to
    )
    # if effective_to explicitly passed as null, that's allowed (reopen) - but was in data

    emp = _load_employee(db, obj.employee_id)
    validate_pattern_assignment(
        db=db,
        employee=emp,
        pattern_id=new_pattern_id,
        effective_from=new_from,
        effective_to=new_to,
        exclude_assignment_id=obj.id,
    )

    obj.pattern_id = new_pattern_id
    obj.effective_from = new_from
    obj.effective_to = new_to
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise _assignment_integrity(err) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.pattern_assignment.update",
        resource_type="pattern_assignment",
        resource_id=obj.id,
        before=before,
        after=_pa_snapshot(obj),
    )
    db.flush()
    return PatternAssignmentOut.model_validate(obj)


@router.delete(
    "/pattern-assignments/{assignment_id}",
    operation_id="pattern_assignments_delete",
    summary="Delete pattern assignment (admin, erroneous only)",
    dependencies=[Depends(require_csrf)],
    openapi_extra={"x-permission": "pattern_assignments.delete"},
)
def delete_pattern_assignment(
    assignment_id: int,
    req: Request,
    ctx: AuthContext = Depends(require_permission("pattern_assignments.delete")),
    db: OrmSession = Depends(get_db),
) -> dict[str, Any]:
    obj = db.get(PatternAssignment, assignment_id)
    if obj is None:
        raise ProblemError(status=404, code="not_found", detail="Pattern assignment not found.")
    before = _pa_snapshot(obj)
    db.delete(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ProblemError(
            status=409,
            code="conflict",
            detail="Pattern assignment is referenced and cannot be deleted.",
        ) from None
    _audit(
        db,
        ctx=ctx,
        req=req,
        action="org.pattern_assignment.delete",
        resource_type="pattern_assignment",
        resource_id=assignment_id,
        before=before,
        after=None,
    )
    db.flush()
    return {"deleted": True, "id": assignment_id}


# ---------- me (ESS self-read) ----------


@router.get(
    "/me/employee",
    operation_id="me_employee_get",
    summary="Get my employee record (self-scoped)",
    openapi_extra={"x-permission": "employees.read_self"},
)
def get_my_employee(
    ctx: AuthContext = Depends(require_permission("employees.read_self")),
    db: OrmSession = Depends(get_db),
) -> EmployeeDetailOut:
    if ctx.user.employee_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No employee record linked to this user."
        )
    return _employee_detail(db, _load_employee(db, ctx.user.employee_id))


@router.get(
    "/me/employee/skills",
    operation_id="me_employee_skills_list",
    summary="List my employee skills (self-scoped)",
    openapi_extra={"x-permission": "employee_skills.read_self"},
)
def list_my_employee_skills(
    ctx: AuthContext = Depends(require_permission("employee_skills.read_self")),
    db: OrmSession = Depends(get_db),
) -> list[EmployeeSkillOut]:
    if ctx.user.employee_id is None:
        raise ProblemError(
            status=404, code="not_found", detail="No employee record linked to this user."
        )
    _load_employee(db, ctx.user.employee_id)
    rows = list(
        db.scalars(
            select(EmployeeSkill)
            .where(EmployeeSkill.employee_id == ctx.user.employee_id)
            .order_by(EmployeeSkill.skill_id)
        ).all()
    )
    return [EmployeeSkillOut.model_validate(r) for r in rows]
