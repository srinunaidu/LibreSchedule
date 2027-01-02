# SPDX-License-Identifier: Apache-2.0
"""Pydantic request/response schemas for B02 auth, users, and audit."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserOut(BaseModel):
    """Public user shape. ``password_hash`` and lockout state are never included."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str | None
    role_code: str
    employee_id: int | None = None
    active: bool
    must_change_password: bool
    external_subject: str | None
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    user: UserOut


class LogoutResponse(BaseModel):
    status: str = "ok"


class CsrfResponse(BaseModel):
    csrf_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=1)


class AcceptTokenRequest(BaseModel):
    token: str
    password: str = Field(min_length=1)


class CreateUserRequest(BaseModel):
    email: EmailStr
    display_name: str | None = None
    role_code: str
    password: str | None = Field(default=None, min_length=1)
    employee_id: int | None = None


class UpdateUserRequest(BaseModel):
    """PATCH body: all fields optional; role/active changes are Admin-only."""

    display_name: str | None = None
    role_code: str | None = None
    active: bool | None = None
    employee_id: int | None = None


class BulkUserActionRequest(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["activate", "deactivate", "set_role"]
    role_code: str | None = None


class UserPage(BaseModel):
    items: list[UserOut]
    total: int
    page: int
    page_size: int


class IssuedTokenResponse(BaseModel):
    token: str
    expires_at: datetime


class AuditEntry(BaseModel):
    """Audit row shape (already redacted server-side)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor_user_id: int | None
    actor_role: str | None
    action: str
    resource_type: str
    resource_id: int | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None
    user_agent: str | None
    request_id: str | None

    @field_validator("ip", mode="before")
    @classmethod
    def _coerce_ip(cls, value: object) -> object:
        # Some DBAPI drivers return inet as ipaddress objects; normalize to str.
        return str(value) if value is not None else None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    total: int
    page: int
    page_size: int


class SignupRequestIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1)


class SignupRequestReceived(BaseModel):
    status: str = "received"
    request_id: int


class SignupStatusOut(BaseModel):
    status: str


class SignupRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    status: str
    requested_at: datetime
    reviewed_at: datetime | None
    reviewed_by: int | None
    review_reason: str | None
    resolved_user_id: int | None


class SignupRequestPage(BaseModel):
    items: list[SignupRequestOut]
    total: int
    page: int
    page_size: int


class SignupApproveRequest(BaseModel):
    role_code: str = "ess"
    review_reason: str | None = Field(default=None, max_length=500)


class SignupRejectRequest(BaseModel):
    review_reason: str = Field(min_length=1, max_length=500)


class SmtpTestRequest(BaseModel):
    to_email: EmailStr


class SmtpTestResponse(BaseModel):
    status: str
    detail: str = ""


class SmtpStatusResponse(BaseModel):
    enabled: bool
    configured: bool
    host: str
    port: int
    from_address: str = Field(serialization_alias="from")
    tls: bool


class JobOut(BaseModel):
    """Job status/progress/result (B04)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    status: str
    progress_pct: int
    progress_message: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    attempts: int
    max_attempts: int
    scope_key: str | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime
    run_after: datetime
    cancel_requested: bool
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobScheduleOut(BaseModel):
    """Scheduled job configuration (V06-S5)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: str
    schedule_type: str
    cron_expr: str | None = None
    interval_minutes: int | None = None
    timezone: str
    payload: dict[str, Any] = Field(default_factory=dict)
    misfire_policy: str
    enabled: bool
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_dispatched_slot: datetime | None = None
    last_job_id: int | None = None
    last_status: str | None = None
    last_error: str | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime


class JobScheduleCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=128)
    schedule_type: str = Field(pattern="^(cron|interval)$")
    cron_expr: str | None = Field(default=None, max_length=200)
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)
    misfire_policy: str = Field(default="skip", pattern="^(skip|run_once)$")
    enabled: bool = True


class JobScheduleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: str | None = Field(default=None, min_length=1, max_length=128)
    schedule_type: str | None = Field(default=None, pattern="^(cron|interval)$")
    cron_expr: str | None = Field(default=None, max_length=200)
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    payload: dict[str, Any] | None = None
    misfire_policy: str | None = Field(default=None, pattern="^(skip|run_once)$")
    enabled: bool | None = None


class JobScheduleListResponse(BaseModel):
    items: list[JobScheduleOut]
    total: int
    limit: int
    offset: int


class BackupFileOut(BaseModel):
    name: str
    size_bytes: int | None = None
    sha256: str | None = None


class BackupDetail(BaseModel):
    id: str
    created_at: str | None = None
    app_version: str | None = None
    db_revision: str | None = None
    checksum_status: str
    total_size_bytes: int = 0
    files: list[BackupFileOut] = Field(default_factory=list)
    row_counts: dict[str, Any] = Field(default_factory=dict)


class BackupListOut(BaseModel):
    items: list[BackupDetail]


class BackupVerifyFileOut(BaseModel):
    name: str
    size_bytes: int | None = None


class BackupVerifyOut(BaseModel):
    backup_id: str
    verified: bool
    checksum_status: str
    missing_files: list[str] = Field(default_factory=list)
    manifest_ok: bool
    files: list[BackupVerifyFileOut] = Field(default_factory=list)


class RestoreCurrentStateOut(BaseModel):
    app_version: str | None = None
    db_revision: str | None = None
    maintenance_mode: bool
    row_counts: dict[str, int] = Field(default_factory=dict)


class RestoreCompatibilityOut(BaseModel):
    backup_db_revision: str | None = None
    current_db_revision: str | None = None
    revision_matches: bool
    backup_app_version: str | None = None
    current_app_version: str | None = None
    app_version_matches: bool


class RestoreImpactOut(BaseModel):
    backup_row_counts: dict[str, Any] = Field(default_factory=dict)
    current_row_counts: dict[str, int] = Field(default_factory=dict)


class RestoreRequiresOut(BaseModel):
    maintenance_mode: bool
    confirmation_phrase: str


class BackupRestorePreviewOut(BaseModel):
    backup_id: str
    backup: BackupDetail
    verification: BackupVerifyOut
    current: RestoreCurrentStateOut
    compatibility: RestoreCompatibilityOut
    impact: RestoreImpactOut
    can_restore: bool
    requires: RestoreRequiresOut
    warnings: list[str] = Field(default_factory=list)


class BackupRestoreIn(BaseModel):
    confirm_backup_id: str
    confirm_phrase: str
    acknowledge_data_loss: bool = False


class UpdateCheckStatusOut(BaseModel):
    enabled: bool = False
    repo: str | None = None
    latest: str | None = None
    current: str | None = None
    checked_at: str | None = None
    compare_url: str | None = None
    status: str = "never"
    last_error: str | None = None


class ReleaseNotesOut(BaseModel):
    """Release notes for portal update confirmation (OPS-1)."""

    repo: str | None = None
    tag: str | None = None
    name: str | None = None
    body: str | None = None
    html_url: str | None = None
    published_at: str | None = None
    status: str = "error"
    error: str | None = None


class WorkerStatusOut(BaseModel):
    last_heartbeat_at: str | None = None
    age_seconds: float | None = None
    healthy: bool = False


class DbStatusOut(BaseModel):
    reachable: bool
    migration_current: str | None = None
    migration_head: str | None = None
    at_head: bool | None = None


class QueueCountsOut(BaseModel):
    queued: int = 0
    running: int = 0
    failed: int = 0
    cancelled: int = 0
    succeeded: int = 0


class LastBackupOut(BaseModel):
    id: str | None = None
    created_at: str | None = None
    checksum_status: str | None = None


class SystemStatusOut(BaseModel):
    version: str
    git_sha: str | None = None
    db: DbStatusOut
    worker: WorkerStatusOut
    queue: QueueCountsOut
    last_backup: LastBackupOut | None = None
    update_check: UpdateCheckStatusOut


class ImportBatchOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    type: str | None = None
    status: str
    filename: str
    sha256: str
    size_bytes: int
    row_count: int = 0
    valid_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    mapping: dict[str, Any] | None = None
    options: dict[str, Any] | None = None
    validate_job_id: int | None = None
    dry_run_job_id: int | None = None
    commit_job_id: int | None = None
    result: dict[str, Any] | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime
    validated_at: datetime | None = None
    dry_run_at: datetime | None = None
    committed_at: datetime | None = None


class ImportBatchListOut(BaseModel):
    items: list[ImportBatchOut]
    total: int
    page: int
    page_size: int


class ImportUploadResponse(BaseModel):
    batch: ImportBatchOut
    duplicate_of: ImportBatchOut | None = None
    warning: str | None = None


class ImportTypeIn(BaseModel):
    type: str = Field(min_length=1)
    confirm_duplicate: bool = False


class ImportMappingIn(BaseModel):
    mapping: dict[str, str] = Field(default_factory=dict)


class ImportCommitIn(BaseModel):
    confirm: bool = False
    allow_partial: bool = False
    deactivate_missing: bool = False
    idempotency_key: str | None = None


class ImportRowOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    batch_id: int
    row_number: int
    raw: dict[str, Any] | None = None
    normalized: dict[str, Any] | None = None
    status: str
    action: str | None = None
    errors: list[dict[str, Any]] | None = None


class ImportRowListOut(BaseModel):
    items: list[ImportRowOut]
    total: int
    page: int
    page_size: int


class ImportTemplateOut(BaseModel):
    type: str
    format: str
    columns: list[str]
