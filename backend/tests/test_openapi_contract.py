# SPDX-License-Identifier: Apache-2.0
"""AC-B02-8: every session-authenticated route declares ``x-permission`` and the
committed OpenAPI spec matches the FastAPI app."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, cast

from libreschedule.main import app

ROOT = Path(__file__).resolve().parents[2]

# Route -> expected x-permission cell (or None = public/token-authenticated).
EXPECTED_PERMISSIONS = {
    ("post", "/api/v1/auth/login"): None,
    ("get", "/api/v1/auth/csrf"): None,
    ("post", "/api/v1/auth/accept-invite"): None,
    ("post", "/api/v1/auth/accept-reset"): None,
    ("post", "/api/v1/auth/signup"): None,
    ("get", "/api/v1/auth/signup/{request_id}"): None,
    ("post", "/api/v1/auth/logout"): "auth.logout",
    ("get", "/api/v1/auth/me"): "auth.me",
    ("post", "/api/v1/auth/change-password"): "auth.change_password",
    ("get", "/api/v1/users"): "users.read",
    ("post", "/api/v1/users"): "users.create",
    ("get", "/api/v1/users/{user_id}"): "users.read",
    ("patch", "/api/v1/users/{user_id}"): "users.update",
    ("post", "/api/v1/users/{user_id}/reset-password"): "users.reset",
    ("post", "/api/v1/users/{user_id}/invite"): "users.invite",
    ("get", "/api/v1/audit"): "audit.read",
    ("get", "/api/v1/audit/export"): "audit.export",
    ("get", "/api/v1/admin/signup-requests"): "signup_requests.read",
    ("get", "/api/v1/admin/signup-requests/{request_id}"): "signup_requests.read",
    ("post", "/api/v1/admin/signup-requests/{request_id}/approve"): "signup_requests.approve",
    ("post", "/api/v1/admin/signup-requests/{request_id}/reject"): "signup_requests.reject",
    ("get", "/api/v1/admin/smtp/status"): "smtp.test",
    ("post", "/api/v1/admin/smtp/test"): "smtp.test",
    ("get", "/api/v1/jobs/{job_id}"): "jobs.read",
    ("post", "/api/v1/jobs/{job_id}/cancel"): "jobs.cancel",
    ("post", "/api/v1/backups"): "backups.create",
    ("get", "/api/v1/backups"): "backups.read",
    ("get", "/api/v1/backups/{backup_id}"): "backups.read",
    ("get", "/api/v1/backups/{backup_id}/download"): "backups.download",
    ("get", "/api/v1/system/status"): "system.read",
    ("get", "/api/v1/system/update-check"): "update_check.read",
    ("post", "/api/v1/system/update-check"): "update_check.run",
    ("get", "/healthz"): None,
    ("get", "/readyz"): None,
}


def _paths() -> dict[str, Any]:
    return cast(dict[str, Any], app.openapi()["paths"])


def test_ac_b02_8_routes_declare_expected_x_permission() -> None:
    paths = _paths()
    for (method, path), expected in EXPECTED_PERMISSIONS.items():
        operation = paths[path][method]
        actual = operation.get("x-permission")
        assert actual == expected, f"{method.upper()} {path}: {actual!r} != {expected!r}"


def test_ac_b02_8_every_session_route_has_x_permission() -> None:
    # No authenticated route may omit the annotation (the exempt set above is
    # exhaustive for public/token-authenticated entry points).
    paths = _paths()
    for path, methods in paths.items():
        if not path.startswith("/api/v1"):
            continue
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            has = "x-permission" in operation
            key = (method, path)
            expected = EXPECTED_PERMISSIONS.get(key, "__missing__")
            if expected == "__missing__":
                assert has, f"{method.upper()} {path} is missing x-permission"
            else:
                assert has == (expected is not None), key


def test_ac_b02_8_generated_spec_matches_committed() -> None:
    sys.path.insert(0, str(ROOT))
    from scripts.check_openapi import SPEC_PATH, render_spec  # noqa: E402

    assert SPEC_PATH.read_text(encoding="utf-8") == render_spec()
