# SPDX-License-Identifier: Apache-2.0
"""In-memory fakes for DB readiness tests (no live PostgreSQL required)."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy.exc import OperationalError


class FakeResult:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalars(self) -> FakeResult:
        return self

    def first(self) -> Any:
        return self._value


class FakeConnection:
    def __init__(self, current: str | None, *, fail_on_version: bool = False) -> None:
        self.current = current
        self.fail_on_version = fail_on_version
        self.statements: list[str] = []

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        return False

    def execute(self, statement: Any) -> FakeResult:
        sql = str(statement)
        self.statements.append(sql)
        if "alembic_version" in sql:
            if self.fail_on_version:
                error = Exception('relation "alembic_version" does not exist')
                raise OperationalError(sql, {}, error)
            return FakeResult(self.current)
        return FakeResult(1)


class FakeEngine:
    """Minimal stand-in for sqlalchemy.Engine used by evaluate_readiness."""

    def __init__(
        self,
        current: str | None = None,
        *,
        connect_error: Exception | None = None,
        fail_on_version: bool = False,
    ) -> None:
        self.current = current
        self.connect_error = connect_error
        self.fail_on_version = fail_on_version
        self.connections: list[FakeConnection] = []

    def connect(self) -> FakeConnection:
        if self.connect_error is not None:
            raise self.connect_error
        connection = FakeConnection(self.current, fail_on_version=self.fail_on_version)
        self.connections.append(connection)
        return connection


def connection_refused() -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception("connection refused"))
