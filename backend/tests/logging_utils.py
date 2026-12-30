# SPDX-License-Identifier: Apache-2.0
"""Test helper: capture formatted log records in memory."""

from __future__ import annotations

import logging


class ListHandler(logging.Handler):
    """Collect formatted log messages for assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(self.format(record))
