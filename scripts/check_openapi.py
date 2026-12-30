#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate or verify the committed OpenAPI contract (api-spec/openapi.yaml).

Usage:
    python scripts/check_openapi.py          # verify committed spec == generated spec
    python scripts/check_openapi.py --update # regenerate and rewrite the committed spec

Exits non-zero on drift so CI fails when the FastAPI app and the committed
spec disagree. Output is deterministic: keys sorted, stable YAML formatting.
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "api-spec" / "openapi.yaml"
HEADER = (
    "# SPDX-License-Identifier: Apache-2.0\n"
    "# Generated from the FastAPI app by `make api-gen`; do not edit by hand.\n"
    "# CI runs `python scripts/check_openapi.py` and fails on drift (AC-3).\n"
)


def render_spec() -> str:
    """Render the FastAPI OpenAPI document as deterministic YAML."""
    # Imported lazily so `--help` works without the backend installed.
    from libreschedule.main import app

    spec = app.openapi()
    body = yaml.safe_dump(
        spec,
        sort_keys=True,
        default_flow_style=False,
        allow_unicode=True,
        width=1000,
    )
    return HEADER + body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--update",
        action="store_true",
        help="rewrite api-spec/openapi.yaml from the FastAPI app",
    )
    args = parser.parse_args(argv)

    rendered = render_spec()

    if args.update:
        SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
        SPEC_PATH.write_text(rendered, encoding="utf-8")
        print(f"wrote {SPEC_PATH.relative_to(ROOT)}")
        return 0

    if not SPEC_PATH.is_file():
        print(
            "api-spec/openapi.yaml is missing; run `make api-gen` and commit the result.",
            file=sys.stderr,
        )
        return 1

    committed = SPEC_PATH.read_text(encoding="utf-8")
    if committed != rendered:
        print(
            "OpenAPI spec is out of date; run `make api-gen` and commit the result.",
            file=sys.stderr,
        )
        diff = difflib.unified_diff(
            committed.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile="committed/api-spec/openapi.yaml",
            tofile="generated/api-spec/openapi.yaml",
        )
        sys.stderr.writelines(diff)
        return 1

    print(f"OpenAPI spec is up to date ({SPEC_PATH.relative_to(ROOT)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
