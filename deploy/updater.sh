#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# LibreSchedule host updater entrypoint (OPS-1). Runs localhost-only updater.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec /usr/bin/env python3 "${SCRIPT_DIR}/updater.py"
