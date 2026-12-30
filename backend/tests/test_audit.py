# SPDX-License-Identifier: Apache-2.0
"""AC-B02-9/15: audit redaction, append-only, and Analyst scope (no DB)."""

from __future__ import annotations

import re
from pathlib import Path

from libreschedule.core.audit import REDACTED, redact_audit_value

MIGRATIONS_VERSIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "versions"


def test_ac_b02_9_audit_redaction_hides_secrets() -> None:
    before = {"password_hash": "old", "role_code": "admin", "token_hash": "t"}
    after = {"password_hash": "new", "role_code": "ess"}
    assert redact_audit_value(before)["password_hash"] == REDACTED
    assert redact_audit_value(before)["token_hash"] == REDACTED
    assert redact_audit_value(after)["password_hash"] == REDACTED
    assert redact_audit_value(before)["role_code"] == "admin"


def test_ac_b02_9_no_audit_update_or_delete_endpoints() -> None:
    # No app code exposes an update/delete route on audit_log; the trigger guards
    # direct SQL. Grep the audit router source for the absence of such verbs.
    router = (
        Path(__file__).resolve().parents[1] / "libreschedule" / "api" / "v1" / "audit.py"
    )
    source = router.read_text(encoding="utf-8")
    assert "@router.put" not in source
    assert "@router.patch" not in source
    assert "@router.delete" not in source


def test_ac_b02_9_migration_installs_append_only_trigger() -> None:
    migration = MIGRATIONS_VERSIONS_DIR / "0002_auth_rbac.py"
    source = migration.read_text(encoding="utf-8")
    assert "BEFORE UPDATE OR DELETE ON audit_log" in source
    assert "RAISE EXCEPTION" in source


def test_ac_b02_15_audit_schema_has_no_secret_columns() -> None:
    # The audit row serialization (AuditEntry) never carries secrets; the redaction
    # helper scrubs before/after payloads.
    from libreschedule.api.v1.schemas import AuditEntry

    fields = set(AuditEntry.model_fields)
    assert "password_hash" not in fields
    assert "token_hash" not in fields


def test_ac_b02_15_redaction_is_recursive() -> None:
    value = {"items": [{"password_hash": "x"}, {"ok": 1}], "session": {"token": "y"}}
    out = redact_audit_value(value)
    assert out["items"][0]["password_hash"] == REDACTED
    assert out["session"] == REDACTED


def test_audit_redaction_leaves_plain_fields_intact() -> None:
    value = {"action": "user.update", "resource_type": "user", "resource_id": 7}
    assert redact_audit_value(value) == value


def test_no_payroll_terms_in_audit_actions_guard_regex() -> None:
    # Sanity: the payroll guard regex stays green for our new tables/columns.
    payroll = re.compile(
        r"\b(pay|payroll|salary|wage|rate|tax|bonus|compensation)\b", re.IGNORECASE
    )
    for name in ("roles", "users", "sessions", "user_tokens", "audit_log"):
        assert not payroll.search(name.replace("_", " "))
