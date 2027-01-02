# SPDX-License-Identifier: Apache-2.0
"""B26: headless bootstrap admin CLI tests (unit + live-PostgreSQL integration)."""

from __future__ import annotations

import io
import json
import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from libreschedule import bootstrap_admin
from libreschedule.core.security import validate_password, verify_password
from libreschedule.db import get_engine
from libreschedule.models import AuditLog, User
from sqlalchemy import select, text
from sqlalchemy.orm import Session as OrmSession

pytestmark = pytest.mark.integration

requires_live_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live PostgreSQL integration test",
)

VALID_PASSWORD = "CorrectHorseBatteryStaple"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        from alembic import command
        from alembic.config import Config
        from libreschedule.db import find_alembic_ini

        command.upgrade(Config(str(find_alembic_ini())), "head")
    yield


@pytest.fixture(autouse=True)
def _clean_auth_tables() -> Iterator[None]:
    if os.environ.get("DATABASE_URL"):
        with get_engine().begin() as conn:
            conn.execute(
                text("TRUNCATE audit_log, user_tokens, sessions, users RESTART IDENTITY CASCADE")
            )
    yield


def _users() -> list[User]:
    with OrmSession(get_engine()) as db:
        return list(db.scalars(select(User).order_by(User.id)).all())


def _audit_rows() -> list[AuditLog]:
    with OrmSession(get_engine()) as db:
        return list(db.scalars(select(AuditLog).order_by(AuditLog.id)).all())


def test_generate_password_passes_policy() -> None:
    password = bootstrap_admin.generate_password()
    assert len(password) >= 12
    assert validate_password(password) == []
    assert bootstrap_admin.generate_password() != password


def test_normalize_email_validates() -> None:
    assert bootstrap_admin.normalize_email("  Admin@Example.com ") == "Admin@example.com"
    with pytest.raises(ValueError):
        bootstrap_admin.normalize_email("not-an-email")
    with pytest.raises(ValueError):
        bootstrap_admin.normalize_email("   ")


@requires_live_db
def test_cli_creates_admin_with_generated_password(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = bootstrap_admin.main(["--email", "admin@example.com", "--name", "Site Admin"])
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)

    assert data["ok"] is True
    assert data["created"] is True
    assert data["generated"] is True
    password = data["generated_password"]
    assert isinstance(password, str)
    assert validate_password(password) == []
    assert "password_file" not in data

    user = data["user"]
    assert user["email"] == "admin@example.com"
    assert user["display_name"] == "Site Admin"
    assert user["role_code"] == "admin"
    assert user["active"] is True
    assert user["must_change_password"] is True
    assert "password_hash" not in user

    with OrmSession(get_engine()) as db:
        row = db.get(User, user["id"])
        assert row is not None
        assert verify_password(password, row.password_hash)
        assert row.role_code == "admin"
        assert row.active is True
        assert row.must_change_password is True

    audits = _audit_rows()
    assert len(audits) == 1
    audit = audits[0]
    assert audit.action == "user.create"
    assert audit.resource_type == "user"
    assert audit.resource_id == user["id"]
    assert audit.actor_role == "cli"
    assert audit.actor_user_id is None
    after = audit.after or {}
    assert after.get("source") == "bootstrap_admin"
    assert "password_hash" not in after
    assert password not in json.dumps(after)
    assert "$argon2id$" not in captured.out
    assert "$argon2id$" not in captured.err


@requires_live_db
def test_cli_refuses_second_admin_unless_allowed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        bootstrap_admin.main(
            ["--email", "first-admin@example.com", "--password", VALID_PASSWORD]
        )
        == 0
    )
    capsys.readouterr()

    rc = bootstrap_admin.main(
        ["--email", "second-admin@example.com", "--password", VALID_PASSWORD]
    )
    assert rc == 2
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["ok"] is False
    assert error["code"] == "admin_exists"
    assert VALID_PASSWORD not in captured.err
    assert VALID_PASSWORD not in captured.out
    assert len(_users()) == 1

    rc = bootstrap_admin.main(
        [
            "--email",
            "second-admin@example.com",
            "--password",
            VALID_PASSWORD,
            "--allow-second-admin",
        ]
    )
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["generated"] is False
    assert "generated_password" not in data
    assert len(_users()) == 2
    assert {u.role_code for u in _users()} == {"admin"}


@requires_live_db
def test_cli_refuses_duplicate_email(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        bootstrap_admin.main(
            ["--email", "dupe@example.com", "--password", VALID_PASSWORD]
        )
        == 0
    )
    capsys.readouterr()
    rc = bootstrap_admin.main(
        [
            "--email",
            "DUPE@example.com",
            "--password",
            VALID_PASSWORD,
            "--allow-second-admin",
        ]
    )
    assert rc == 2
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "email_exists"
    assert len(_users()) == 1


@requires_live_db
def test_cli_reads_password_from_existing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    password_file = tmp_path / "admin.pw"
    password_file.write_text(VALID_PASSWORD + "\n", encoding="utf-8")
    password_file.chmod(0o600)

    rc = bootstrap_admin.main(
        ["--email", "file-admin@example.com", "--password-file", str(password_file)]
    )
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["generated"] is False
    assert "generated_password" not in data
    assert VALID_PASSWORD not in captured.out
    assert VALID_PASSWORD not in captured.err

    users = _users()
    assert len(users) == 1
    assert verify_password(VALID_PASSWORD, users[0].password_hash)
    assert password_file.read_text(encoding="utf-8").strip() == VALID_PASSWORD


@requires_live_db
def test_cli_writes_generated_password_file_with_0600(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    password_file = tmp_path / "generated.pw"
    rc = bootstrap_admin.main(
        ["--email", "generated@example.com", "--password-file", str(password_file)]
    )
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["generated"] is True
    assert "generated_password" not in data
    assert data["password_file"] == str(password_file)
    assert password_file.is_file()
    assert stat.S_IMODE(password_file.stat().st_mode) == 0o600

    password = password_file.read_text(encoding="utf-8").strip()
    assert validate_password(password) == []
    assert password not in captured.out
    assert password not in captured.err
    users = _users()
    assert len(users) == 1
    assert verify_password(password, users[0].password_hash)


@requires_live_db
def test_cli_rejects_weak_password_without_leaking(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = bootstrap_admin.main(["--email", "weak@example.com", "--password", "short"])
    assert rc == 2
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["ok"] is False
    assert error["code"] == "validation_error"
    assert "at least" in error["error"]
    assert "short" not in captured.err
    assert captured.out == ""
    assert len(_users()) == 0
    assert _audit_rows() == []


@requires_live_db
def test_cli_reads_password_from_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(VALID_PASSWORD + "\n"))
    rc = bootstrap_admin.main(["--email", "stdin@example.com", "--password-stdin"])
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["generated"] is False
    assert "generated_password" not in data
    users = _users()
    assert len(users) == 1
    assert verify_password(VALID_PASSWORD, users[0].password_hash)


@requires_live_db
def test_cli_does_not_write_file_when_admin_already_exists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        bootstrap_admin.main(["--email", "exists@example.com", "--password", VALID_PASSWORD])
        == 0
    )
    capsys.readouterr()
    password_file = tmp_path / "should-not-exist.pw"
    rc = bootstrap_admin.main(
        ["--email", "another@example.com", "--password-file", str(password_file)]
    )
    assert rc == 2
    assert not password_file.exists()
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "admin_exists"
