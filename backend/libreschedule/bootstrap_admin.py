# SPDX-License-Identifier: Apache-2.0
"""Bootstrap the first administrator account (B26).

This module is the headless/CLI path used by ``deploy/init-admin.sh``. It
creates a single active Admin user with ``must_change_password=True`` so the
first login forces a password change, writes a ``user.create`` audit row via
the shared audit helper, and never logs passwords or password hashes.

Usage:
  python -m libreschedule.bootstrap_admin --email admin@example.com --name Admin
  python -m libreschedule.bootstrap_admin --email admin@example.com --password-stdin
  python -m libreschedule.bootstrap_admin --email admin@example.com --password-file /secure/pw

When no password is supplied, a strong one-time password is generated with
``secrets`` and included once in the JSON output as ``generated_password``
(unless it is written to a password file with mode 0600 instead).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.config import get_settings
from libreschedule.core.audit import write_audit
from libreschedule.core.security import validate_password
from libreschedule.db import get_engine
from libreschedule.errors import ProblemError
from libreschedule.models import User
from libreschedule.services.auth import validate_and_hash_password

ADMIN_ROLE = "admin"
_EMAIL_ADAPTER: TypeAdapter[EmailStr] = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class BootstrapOutcome:
    """Result of creating the bootstrap admin (no password hash stored)."""

    user: User
    generated: bool
    generated_password: str | None = None
    password_file: str | None = None

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": True,
            "created": True,
            "generated": self.generated,
            "user": public_snapshot(self.user),
        }
        if self.generated_password is not None:
            payload["generated_password"] = self.generated_password
        if self.password_file is not None:
            payload["password_file"] = self.password_file
        return payload


def public_snapshot(user: User) -> dict[str, Any]:
    """Return the non-secret public fields of a user for output/audit."""
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "role_code": user.role_code,
        "active": user.active,
        "must_change_password": user.must_change_password,
    }


def normalize_email(value: str) -> str:
    """Validate and normalize an email address (same rules as API schemas)."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("email is required")
    try:
        validated = _EMAIL_ADAPTER.validate_python(cleaned)
    except ValidationError as exc:
        raise ValueError("invalid email address") from exc
    return str(validated)


def generate_password() -> str:
    """Generate a strong random one-time password that passes policy."""
    min_length = max(24, get_settings().password_min_length)
    while True:
        candidate = secrets.token_urlsafe(min_length)
        if not validate_password(candidate):
            return candidate


def _read_password_file(path: Path) -> str:
    if not path.is_file():
        raise ProblemError(
            status=400,
            code="password_file_error",
            detail=f"Password file not found: {path}",
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProblemError(
            status=400, code="password_file_error", detail="Could not read password file."
        ) from exc
    password = raw.rstrip("\r\n")
    if not password:
        raise ProblemError(
            status=400, code="password_file_error", detail="Password file is empty."
        )
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        print(
            f"warning: password file {path} is accessible by group/others; "
            "chmod 600 is recommended.",
            file=sys.stderr,
        )
    return password


def _write_password_file(path: Path, password: str) -> None:
    parent = path.parent
    if not parent.exists() or not parent.is_dir():
        raise ProblemError(
            status=400,
            code="password_file_error",
            detail=f"Parent directory does not exist: {parent}",
        )
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError as exc:
        raise ProblemError(
            status=409,
            code="password_file_exists",
            detail=f"Refusing to overwrite existing password file: {path}",
        ) from exc
    except OSError as exc:
        raise ProblemError(
            status=400, code="password_file_error", detail="Could not create password file."
        ) from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(password + "\n")
        os.chmod(path, 0o600)
    except OSError as exc:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        raise ProblemError(
            status=400, code="password_file_error", detail="Could not write password file."
        ) from exc


def _check_can_create(
    db: OrmSession, *, email: str, allow_second_admin: bool
) -> None:
    existing_user = db.scalars(select(User).where(User.email == email)).first()
    if existing_user is not None:
        raise ProblemError(
            status=409,
            code="email_exists",
            detail="A user with this email already exists.",
        )
    if not allow_second_admin:
        existing_admin = db.scalars(
            select(User).where(User.role_code == ADMIN_ROLE).limit(1)
        ).first()
        if existing_admin is not None:
            raise ProblemError(
                status=409,
                code="admin_exists",
                detail=(
                    "An administrator already exists; pass --allow-second-admin "
                    "to create another."
                ),
            )


def create_bootstrap_admin(
    db: OrmSession,
    *,
    email: str,
    password: str,
    display_name: str | None = None,
    allow_second_admin: bool = False,
) -> User:
    """Create an active Admin with forced password change, audited as cli."""
    normalized = normalize_email(email)
    _check_can_create(db, email=normalized, allow_second_admin=allow_second_admin)
    password_hash = validate_and_hash_password(password)
    name = display_name.strip() if display_name and display_name.strip() else None
    user = User(
        email=normalized,
        display_name=name,
        password_hash=password_hash,
        role_code=ADMIN_ROLE,
        active=True,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    write_audit(
        db,
        action="user.create",
        resource_type="user",
        resource_id=user.id,
        after={**public_snapshot(user), "source": "bootstrap_admin"},
        actor_user_id=None,
        actor_role="cli",
        ip=None,
        user_agent=None,
        request_id=None,
    )
    db.commit()
    db.refresh(user)
    return user


def _resolve_password(args: argparse.Namespace) -> tuple[str, bool, Path | None]:
    """Return (password, generated, password_file_to_write)."""
    raw_password = args.password
    if isinstance(raw_password, str):
        return raw_password, False, None
    if bool(args.password_stdin):
        password = sys.stdin.readline().rstrip("\r\n")
        if not password:
            raise ProblemError(
                status=400, code="password_input_error", detail="No password on stdin."
            )
        return password, False, None
    raw_password_file = args.password_file
    password_file = Path(raw_password_file) if isinstance(raw_password_file, str) else None
    if password_file is not None and password_file.exists():
        return _read_password_file(password_file), False, None
    generated = generate_password()
    return generated, True, password_file


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m libreschedule.bootstrap_admin",
        description=(
            "Create the first LibreSchedule Admin user (active, role admin, "
            "must change password at first login). Prints JSON; secrets are never logged."
        ),
    )
    parser.add_argument("--email", required=True, help="Admin email address")
    parser.add_argument(
        "--name",
        "--display-name",
        dest="name",
        default=None,
        help="Display name (default: unset)",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--password",
        default=None,
        help="Password value (prefer --password-stdin or --password-file)",
    )
    group.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the password from the first line of stdin",
    )
    group.add_argument(
        "--password-file",
        default=None,
        help=(
            "Read the password from PATH if it exists; otherwise, when a password "
            "is generated, write it to PATH with mode 0600 instead of printing it"
        ),
    )
    parser.add_argument(
        "--allow-second-admin",
        action="store_true",
        help="Allow creating another Admin when one already exists",
    )
    return parser


def _error_payload(code: str, detail: str, *, status: int = 2) -> dict[str, Any]:
    return {"ok": False, "status": status, "code": code, "error": detail}


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        email = normalize_email(args.email)
    except ValueError as exc:
        print(
            json.dumps(_error_payload("validation_error", str(exc), status=422)),
            file=sys.stderr,
        )
        return 2

    written_file: Path | None = None
    try:
        engine = get_engine()
        with OrmSession(engine) as db:
            _check_can_create(
                db,
                email=email,
                allow_second_admin=bool(args.allow_second_admin),
            )
            password, generated, output_file = _resolve_password(args)
            password_hash = validate_and_hash_password(password)
            raw_name = args.name
            name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None
            user = User(
                email=email,
                display_name=name,
                password_hash=password_hash,
                role_code=ADMIN_ROLE,
                active=True,
                must_change_password=True,
            )
            db.add(user)
            db.flush()
            if output_file is not None:
                _write_password_file(output_file, password)
                written_file = output_file
            try:
                write_audit(
                    db,
                    action="user.create",
                    resource_type="user",
                    resource_id=user.id,
                    after={**public_snapshot(user), "source": "bootstrap_admin"},
                    actor_user_id=None,
                    actor_role="cli",
                    ip=None,
                    user_agent=None,
                    request_id=None,
                )
                db.commit()
            except Exception:
                db.rollback()
                if written_file is not None:
                    written_file.unlink(missing_ok=True)
                raise
            db.refresh(user)
            outcome = BootstrapOutcome(
                user=user,
                generated=generated,
                # Never echo a generated password that was saved to a 0600 file.
                generated_password=password if generated and written_file is None else None,
                password_file=str(written_file) if written_file is not None else None,
            )
    except ProblemError as exc:
        print(
            json.dumps(_error_payload(exc.code, exc.detail, status=exc.status)),
            file=sys.stderr,
        )
        return 2
    except Exception:  # noqa: BLE001 - CLI boundary: never leak internals/secrets
        print(
            json.dumps(
                _error_payload(
                    "internal_error",
                    "Bootstrap failed; check database connectivity and migrations.",
                )
            ),
            file=sys.stderr,
        )
        return 1

    print(json.dumps(outcome.as_dict(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
