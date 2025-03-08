"""Opt-in structured logging: one JSON object per line on stderr.

Enabled by the ``--log-json`` global flag or ``ASTROVAULT_LOG_JSON=1``. The CLI
logs command start and finish with the command name, exit code, and duration.
Actor identities, database paths, and record contents are never logged, so
the stream is safe to ship to a log aggregator.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from astrovault.validation_dates import (
    format_datetime,
    utc_now,
)

ENV_VAR = "ASTROVAULT_LOG_JSON"


def logging_enabled(flag: bool) -> bool:
    if flag:
        return True
    return os.environ.get(ENV_VAR, "").strip().lower() in ("1", "true", "yes")


def log_event(event: str, **fields: Any) -> None:
    record = {"timestamp": format_datetime(utc_now()), "event": event, **fields}
    print(json.dumps(record, sort_keys=True), file=sys.stderr)
