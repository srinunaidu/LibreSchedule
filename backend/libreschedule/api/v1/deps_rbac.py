# SPDX-License-Identifier: Apache-2.0
"""RBAC and CSRF dependencies (foundation §5 matrix, AD-6)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request

from libreschedule.api.v1.deps_auth import AuthContext, get_auth_context
from libreschedule.core.csrf import (
    CSRF_COOKIE_NAME,
    configured_origin,
    same_origin,
    validate_csrf_token,
)
from libreschedule.core.permissions import permission_allowed
from libreschedule.core.security import constant_time_equals
from libreschedule.errors import (
    CODE_CSRF_FAILURE,
    CODE_PASSWORD_CHANGE_REQUIRED,
    ProblemError,
)

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def require_permission(cell: str) -> Callable[..., AuthContext]:
    """Build a dependency enforcing the given permission cell.

    Inactive users are rejected in ``get_auth_context``; a ``must_change_password``
    user is blocked from every non-``auth.*`` cell (contract §5). Denied requests
    return 403 ``forbidden``.
    """

    def _dependency(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        user = ctx.user
        if user.must_change_password and not cell.startswith("auth."):
            raise ProblemError(
                status=403,
                code=CODE_PASSWORD_CHANGE_REQUIRED,
                detail="Password change required before continuing.",
            )
        if not permission_allowed(user.role_code, cell):
            raise ProblemError(
                status=403,
                code="forbidden",
                detail="You do not have permission to perform this action.",
            )
        return ctx

    return _dependency


def require_csrf(
    request: Request, ctx: AuthContext = Depends(get_auth_context)
) -> None:
    """Enforce the CSRF double-submit token on mutating methods (contract §6).

    Missing/invalid ``X-CSRF-Token`` or a mismatched ``Origin``/``Referer``
    return 403 ``csrf_failure``.
    """
    if request.method not in MUTATING_METHODS:
        return
    supplied = request.headers.get("x-csrf-token")
    if not validate_csrf_token(supplied, ctx.session.csrf_token_hash):
        raise ProblemError(
            status=403, code=CODE_CSRF_FAILURE, detail="Invalid or missing CSRF token."
        )
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not same_origin(origin, configured_origin()):
        raise ProblemError(
            status=403, code=CODE_CSRF_FAILURE, detail="Cross-origin request rejected."
        )


def require_public_csrf(request: Request) -> None:
    """CSRF double-submit for unauthenticated public POSTs (B03a signup).

    Validates ``X-CSRF-Token`` header against the ``ls_csrf`` cookie (not
    HttpOnly) plus Origin/Referer same-origin check. No session required.
    """
    if request.method not in MUTATING_METHODS:
        return
    supplied = request.headers.get("x-csrf-token")
    cookie = request.cookies.get(CSRF_COOKIE_NAME)
    if not supplied or not cookie:
        raise ProblemError(
            status=403, code=CODE_CSRF_FAILURE, detail="Invalid or missing CSRF token."
        )
    if not constant_time_equals(supplied.encode("utf-8"), cookie.encode("utf-8")):
        raise ProblemError(
            status=403, code=CODE_CSRF_FAILURE, detail="Invalid or missing CSRF token."
        )
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not same_origin(origin, configured_origin()):
        raise ProblemError(
            status=403, code=CODE_CSRF_FAILURE, detail="Cross-origin request rejected."
        )
