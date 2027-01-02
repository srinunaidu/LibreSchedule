# SPDX-License-Identifier: Apache-2.0
"""FK hardening for immutable schedule audit snapshots.

Revision ID: 0023_fk_hardening
Revises: 0022_phase1_2_ops
Create Date: 2027-01-02
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0023_fk_hardening"
down_revision: str | None = "0022_phase1_2_ops"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GENESIS_HASH = "0" * 64


def _iso_dt(value: Any) -> str:
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    elif isinstance(value, datetime):
        parsed = value
    else:
        return str(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC).isoformat()
    return parsed.astimezone(UTC).isoformat()


def _payload(row: Any) -> dict[str, Any]:
    def iso_date(value: Any) -> str | None:
        return value.isoformat() if value is not None else None

    return {
        "week_start": iso_date(row["week_start"]),
        "edit_date": iso_date(row["edit_date"]),
        "action": row["action"],
        "reason": row["reason"],
        "before": row["before"],
        "after": row["after"],
        "actor_role": row["actor_role"],
        "ip": str(row["ip"]) if row["ip"] is not None else None,
        "user_agent": row["user_agent"],
        "request_id": row["request_id"],
        "created_at": _iso_dt(row["created_at"]),
    }


def _entry_hash(prev_hash: str, row: Any) -> str:
    canonical = json.dumps(
        _payload(row), sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


def upgrade() -> None:
    op.execute(
        "ALTER TABLE schedule_edit_audits "
        "DISABLE TRIGGER schedule_edit_audits_no_update_delete"
    )
    # Clear dangling snapshot references before adding FKs.
    op.execute(
        "UPDATE schedule_edit_audits a SET schedule_id = NULL "
        "WHERE schedule_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM schedules s WHERE s.id = a.schedule_id)"
    )
    op.execute(
        "UPDATE schedule_edit_audits a SET site_id = NULL "
        "WHERE site_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM sites s WHERE s.id = a.site_id)"
    )
    op.execute(
        "UPDATE schedule_edit_audits a SET assignment_id = NULL "
        "WHERE assignment_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM schedule_assignments sa WHERE sa.id = a.assignment_id)"
    )
    op.execute(
        "UPDATE schedule_edit_audits a SET actor_user_id = NULL "
        "WHERE actor_user_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM users u WHERE u.id = a.actor_user_id)"
    )
    # Recompute the hash chain using the FK-independent payload so future
    # ON DELETE SET NULL actions do not invalidate verification.
    if not op.get_context().as_sql:
        conn = op.get_bind()
        rows = list(
            conn.execute(sa.text("SELECT * FROM schedule_edit_audits ORDER BY id ASC")).mappings()
        )
        prev_hash = GENESIS_HASH
        for row in rows:
            entry_hash = _entry_hash(prev_hash, row)
            conn.execute(
                sa.text(
                    "UPDATE schedule_edit_audits SET prev_hash = :prev, entry_hash = :entry "
                    "WHERE id = :id"
                ),
                {"prev": prev_hash, "entry": entry_hash, "id": row["id"]},
            )
            prev_hash = entry_hash

    op.create_foreign_key(
        "fk_schedule_edit_audits_schedule_id",
        "schedule_edit_audits",
        "schedules",
        ["schedule_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_schedule_edit_audits_site_id",
        "schedule_edit_audits",
        "sites",
        ["site_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_schedule_edit_audits_assignment_id",
        "schedule_edit_audits",
        "schedule_assignments",
        ["assignment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_schedule_edit_audits_actor_user_id",
        "schedule_edit_audits",
        "users",
        ["actor_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION schedule_edit_audits_append_only()
        RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE'
               AND NEW.id = OLD.id
               AND NEW.week_start IS NOT DISTINCT FROM OLD.week_start
               AND NEW.edit_date IS NOT DISTINCT FROM OLD.edit_date
               AND NEW.action = OLD.action
               AND NEW.reason IS NOT DISTINCT FROM OLD.reason
               AND NEW.before IS NOT DISTINCT FROM OLD.before
               AND NEW.after IS NOT DISTINCT FROM OLD.after
               AND NEW.actor_role IS NOT DISTINCT FROM OLD.actor_role
               AND NEW.ip IS NOT DISTINCT FROM OLD.ip
               AND NEW.user_agent IS NOT DISTINCT FROM OLD.user_agent
               AND NEW.request_id IS NOT DISTINCT FROM OLD.request_id
               AND NEW.created_at = OLD.created_at
               AND NEW.prev_hash IS NOT DISTINCT FROM OLD.prev_hash
               AND NEW.entry_hash IS NOT DISTINCT FROM OLD.entry_hash
               AND (NEW.schedule_id IS NULL OR NEW.schedule_id = OLD.schedule_id)
               AND (NEW.site_id IS NULL OR NEW.site_id = OLD.site_id)
               AND (NEW.assignment_id IS NULL OR NEW.assignment_id = OLD.assignment_id)
               AND (NEW.actor_user_id IS NULL OR NEW.actor_user_id = OLD.actor_user_id)
               AND (
                   NEW.schedule_id IS DISTINCT FROM OLD.schedule_id
                   OR NEW.site_id IS DISTINCT FROM OLD.site_id
                   OR NEW.assignment_id IS DISTINCT FROM OLD.assignment_id
                   OR NEW.actor_user_id IS DISTINCT FROM OLD.actor_user_id
               )
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION
                'schedule_edit_audits is append-only; only FK nullification is allowed';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "ALTER TABLE schedule_edit_audits "
        "ENABLE TRIGGER schedule_edit_audits_no_update_delete"
    )


def downgrade() -> None:
    # Forward-only migrations (foundation §7); downgrade intentionally unsupported.
    pass
