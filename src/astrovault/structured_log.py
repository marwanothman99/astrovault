"""Structured logging on the standard library ``logging`` package.

Logging is opt-in: it turns on with ``--log-json`` (or
``ASTROVAULT_LOG_JSON=1``), an explicit ``--log-level`` (or
``ASTROVAULT_LOG_LEVEL``), or a ``--log-file`` destination. Without any of
those the CLI stays silent on stderr, exactly as before. Records go to
stderr, and additionally append to the log file when one is named; a
newly created log file is ``0600`` because it may name actors.

Every record carries a fixed, documented field set: ``timestamp``,
``level``, ``event``, ``correlation_id``, ``command``, ``actor`` (only
when an actor is known), and ``db`` (the database *file name* only,
never its directory). Event-specific fields are limited to identifiers
and outcomes: mutation events name entity/action/id, error events name
the error code and exit code. Record payloads, audit detail, secrets,
and filesystem paths beyond the database basename are never logged, so
the stream is safe to ship to a log aggregator.

The correlation id is one ``uuid4`` hex string per CLI invocation
unless ``--correlation-id`` overrides it with a validated value, so a
command's start, mutation, error, and finish records — and its row in
``error_events`` — can be tied together after the fact.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import sys
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from astrovault.errors import refuse, unusable
from astrovault.validation_dates import format_datetime, utc_now

ENV_VAR = "ASTROVAULT_LOG_JSON"
LEVEL_ENV_VAR = "ASTROVAULT_LOG_LEVEL"
LEVELS = ("debug", "info", "warning", "error")
_LEVEL_NUMBERS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}
_CORRELATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,63}$")
# Fields a caller may add to a record. Anything else is dropped rather
# than logged, so a future call site cannot leak a payload by accident.
_ALLOWED_FIELDS = frozenset(
    {
        "action",
        "duration_ms",
        "entity",
        "entity_id",
        "error_code",
        "exit_code",
        "mutating",
        "permission",
    }
)


def logging_enabled(flag: bool) -> bool:
    """Whether ``--log-json``/``ASTROVAULT_LOG_JSON`` asks for JSON logs."""
    if flag:
        return True
    return os.environ.get(ENV_VAR, "").strip().lower() in ("1", "true", "yes")


def resolve_level(flag: str | None) -> str | None:
    """The explicit log level from flag or environment, validated.

    Returns ``None`` when neither names a level (the caller then
    defaults to ``info`` if logging is on for another reason). An
    unrecognised value is a typed refusal, never a silent default.
    """
    raw = flag if flag is not None else os.environ.get(LEVEL_ENV_VAR)
    if raw is None or not raw.strip():
        return None
    level = raw.strip().lower()
    if level not in _LEVEL_NUMBERS:
        raise refuse(
            "invalid_log_level",
            f"log level must be one of {', '.join(LEVELS)}: {raw!r}",
        )
    return level


def resolve_correlation_id(override: str | None) -> str:
    """A validated operator-supplied correlation id, or a fresh uuid4 hex."""
    if override is None:
        return uuid.uuid4().hex
    if not _CORRELATION_RE.match(override):
        raise refuse(
            "invalid_correlation_id",
            f"correlation id must match [A-Za-z0-9][A-Za-z0-9_-]{{7,63}}: {override!r}",
        )
    return override


@dataclass
class LogConfig:
    """One invocation's logging setup; the context every record shares."""

    level: str = "info"
    json_format: bool = False
    correlation_id: str = ""
    command: str = ""
    actor: str | None = None
    db_name: str = ""
    log_file: str | None = None
    enabled: bool = False
    _logger: logging.Logger | None = field(default=None, repr=False)
    _streams: list[TextIO] = field(default_factory=list, repr=False)

    def summary(self) -> dict[str, object]:
        """The health-report view: shape only, never a filesystem path."""
        return {
            "enabled": self.enabled,
            "level": self.level,
            "format": "json" if self.json_format else "text",
            "correlation_id": self.correlation_id or None,
            "log_file": Path(self.log_file).name if self.log_file else None,
        }


_CURRENT: contextvars.ContextVar[LogConfig | None] = contextvars.ContextVar(
    "astrovault_log_config", default=None
)


def current_config() -> LogConfig | None:
    """The active invocation's log config, if logging was configured."""
    return _CURRENT.get()


class _RecordFormatter(logging.Formatter):
    """Render the documented field set as one JSON object or one text line."""

    def __init__(self, config: LogConfig) -> None:
        super().__init__()
        self._config = config

    def format(self, record: logging.LogRecord) -> str:
        fields: Mapping[str, Any] = getattr(record, "astrovault_fields", {})
        payload: dict[str, Any] = {
            "timestamp": format_datetime(utc_now()),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            "correlation_id": self._config.correlation_id,
            "command": self._config.command,
        }
        if self._config.actor:
            payload["actor"] = self._config.actor
        if self._config.db_name:
            payload["db"] = self._config.db_name
        payload.update(fields)
        if self._config.json_format:
            return json.dumps(payload, sort_keys=True)
        extras = " ".join(f"{key}={payload[key]}" for key in sorted(fields))
        head = (
            f"{payload['timestamp']} {payload['level']} {payload['event']} "
            f"correlation_id={payload['correlation_id']} command={payload['command']}"
        )
        return f"{head} {extras}".rstrip()


def _open_log_file(path: str) -> TextIO:
    """Open the log file for appending, creating it ``0600``.

    An existing file is tightened to ``0600`` too, like the database:
    a log restored or copied with loose permissions must not stay
    world-readable while it names actors.
    """
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.chmod(target, 0o600)
    except OSError as exc:
        raise unusable("log_file_unusable", f"cannot open log file {path}: {exc}") from exc
    return os.fdopen(descriptor, "a", encoding="utf-8")


@contextlib.contextmanager
def configure_logging(config: LogConfig) -> Iterator[LogConfig]:
    """Install ``config`` for one invocation, then tear it down.

    A disabled config installs nothing and every ``log_event`` is a
    no-op, preserving the silent default. Handlers are built per
    invocation (stderr always, the log file when named) and closed on
    exit so repeated ``main()`` calls in one process never accumulate
    handlers or write to a previous invocation's file.
    """
    token = _CURRENT.set(config)
    try:
        if config.enabled:
            logger = logging.getLogger("astrovault")
            logger.setLevel(_LEVEL_NUMBERS[config.level])
            logger.propagate = False
            formatter = _RecordFormatter(config)
            stderr_handler = logging.StreamHandler(sys.stderr)
            stderr_handler.setFormatter(formatter)
            logger.addHandler(stderr_handler)
            config._logger = logger
            if config.log_file:
                stream = _open_log_file(config.log_file)
                config._streams.append(stream)
                file_handler = logging.StreamHandler(stream)
                file_handler.setFormatter(formatter)
                logger.addHandler(file_handler)
        yield config
    finally:
        if config._logger is not None:
            for handler in list(config._logger.handlers):
                config._logger.removeHandler(handler)
                handler.flush()
            config._logger = None
        for stream in config._streams:
            stream.close()
        config._streams.clear()
        _CURRENT.reset(token)


def log_event(event: str, *, level: str = "info", **fields: Any) -> None:
    """Emit one record if logging is on and ``level`` passes the filter.

    Only allowlisted fields ride along; anything else a call site
    passes is dropped here, at the one choke point, rather than
    trusted to every future caller.
    """
    config = _CURRENT.get()
    if config is None or not config.enabled or config._logger is None:
        return
    safe = {key: value for key, value in fields.items() if key in _ALLOWED_FIELDS}
    config._logger.log(_LEVEL_NUMBERS[level], event, extra={"astrovault_fields": safe})


def log_mutation(action: str, entity: str, entity_id: str) -> None:
    """The info-level record for one audited mutation: ids, no payload."""
    log_event("mutation", action=action, entity=entity, entity_id=entity_id)
