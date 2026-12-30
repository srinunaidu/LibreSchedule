# SPDX-License-Identifier: Apache-2.0
"""Pydantic request/response schemas for B02 auth, users, and audit."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserOut(BaseModel):
    """Public user shape. ``password_hash`` and lockout state are never included."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str | None
    role_code: str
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


class UpdateUserRequest(BaseModel):
    """PATCH body: all fields optional; role/active changes are Admin-only."""

    display_name: str | None = None
    role_code: str | None = None
    active: bool | None = None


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
