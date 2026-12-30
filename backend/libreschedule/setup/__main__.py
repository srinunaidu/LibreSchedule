# SPDX-License-Identifier: Apache-2.0
"""Headless config apply CLI (B10).

Usage:
  python -m libreschedule.setup apply --file config.json [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session as OrmSession

from libreschedule.core.audit import write_audit
from libreschedule.db import get_engine
from libreschedule.services.setup import (
    apply_config,
    parse_config_document,
    sha256_bytes,
)


def _cmd_apply(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        print(json.dumps({"ok": False, "error": f"file not found: {path}"}), file=sys.stderr)
        return 2
    raw_bytes = path.read_bytes()
    # parse JSON (or YAML if available)
    name = path.name.lower()
    if name.endswith((".yaml", ".yml")):
        try:
            import yaml

            raw = yaml.safe_load(raw_bytes)
        except Exception as e:
            print(json.dumps({"ok": False, "error": f"invalid YAML: {e}"}), file=sys.stderr)
            return 2
    else:
        try:
            raw = json.loads(raw_bytes.decode("utf-8"))
        except Exception as e:
            print(json.dumps({"ok": False, "error": f"invalid JSON: {e}"}), file=sys.stderr)
            return 2
    if not isinstance(raw, dict):
        print(json.dumps({"ok": False, "error": "config must be a JSON object"}), file=sys.stderr)
        return 2

    try:
        cfg = parse_config_document(raw)
    except Exception as e:
        detail = getattr(e, "detail", str(e))
        errors = getattr(e, "errors", None)
        print(
            json.dumps({"ok": False, "error": detail, "errors": errors or []}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    sha = sha256_bytes(raw_bytes)
    engine = get_engine()
    with OrmSession(engine) as db:
        try:
            summary = apply_config(db, cfg, actor_user_id=None, dry_run=bool(args.dry_run))
            summary.sha256 = sha
            if args.dry_run:
                # Roll back mutations but still persist the audit event (AC-B10-8).
                db.rollback()
            write_audit(
                db,
                action="config.apply",
                resource_type="config",
                resource_id=None,
                before=None,
                after={
                    "sha256": sha,
                    "dry_run": bool(args.dry_run),
                    "version": cfg.version,
                    "created": summary.created,
                    "updated": summary.updated,
                    "skipped": summary.skipped,
                    "errors": summary.errors,
                    "source": "cli",
                },
                actor_user_id=None,
                actor_role="cli",
                ip=None,
                user_agent=None,
                request_id=None,
            )
            db.commit()
        except Exception as e:
            db.rollback()
            detail = getattr(e, "detail", str(e))
            errors = getattr(e, "errors", None)
            print(
                json.dumps(
                    {"ok": False, "error": detail, "errors": errors or [], "sha256": sha},
                    ensure_ascii=False,
                ),
                file=sys.stderr,
            )
            return 2
    out = {"ok": True, "dry_run": bool(args.dry_run), **summary.as_dict()}
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m libreschedule.setup", description="LibreSchedule setup/config CLI"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_apply = sub.add_parser("apply", help="Apply a declarative config file")
    p_apply.add_argument("--file", required=True, help="Path to config JSON/YAML file")
    p_apply.add_argument(
        "--dry-run", action="store_true", help="Validate and show diff summary without writing"
    )
    p_apply.set_defaults(func=_cmd_apply)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
