"""Bulk telemetry ingest from CSV or JSON-lines files.

Row semantics are the shared ingest contract (see
``ingest_common``): savepoint per row, whole-file rollback by
default, ``skip_invalid`` partial commit, ``dry_run`` validation
only, envelope errors exit 2.

CSV header is exactly ``channel,recorded_at,value,quality`` (quality
may be blank for ``good``). JSON lines are objects with ``channel``,
``recorded_at``, ``value`` (decimal text or integer) or
``value_milli``, and optional ``quality``. Values go through the same
single-reading path, so range refusal, quality flagging, and alert
dedupe apply identically.
"""

from __future__ import annotations

from astrovault import telemetry
from astrovault.errors import refuse
from astrovault.ingest_common import INGEST_FORMATS, check_row_fields, run_ingest
from astrovault.store import Store

CSV_HEADER = ("channel", "recorded_at", "value", "quality")
_FIELDS = frozenset({"channel", "recorded_at", "value", "value_milli", "quality"})

__all__ = ["CSV_HEADER", "INGEST_FORMATS", "ingest_readings"]


def _row_kwargs(raw: object) -> dict[str, object]:
    """Validate one parsed row's shape into record_reading kwargs."""
    row = check_row_fields(raw, _FIELDS)
    channel = row.get("channel")
    recorded_at = row.get("recorded_at")
    if not isinstance(channel, str) or not isinstance(recorded_at, str):
        raise refuse("ingest_row_shape", "channel and recorded_at must be text")
    value = row.get("value")
    if value is not None and not isinstance(value, str | int):
        raise refuse("ingest_row_shape", "value must be decimal text or an integer")
    value_milli = row.get("value_milli")
    if value_milli is not None and not isinstance(value_milli, int):
        raise refuse("ingest_row_shape", "value_milli must be an integer")
    quality = row.get("quality") or "good"
    if not isinstance(quality, str):
        raise refuse("ingest_row_shape", "quality must be text")
    return {
        "channel_code": channel,
        "recorded_at": recorded_at,
        "value": value,
        "value_milli": value_milli,
        "quality": quality,
    }


def _apply(store: Store, actor: str, kwargs: dict[str, object]) -> dict[str, int]:
    result = telemetry.record_reading(store, actor=actor, **kwargs)  # type: ignore[arg-type]
    return {"alerts_opened": 1 if result["alert_created"] else 0}


def ingest_readings(
    store: Store,
    *,
    actor: str,
    path: str,
    input_format: str | None = None,
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Ingest one file; returns the row report (CLI exits 1 on failures)."""
    return run_ingest(
        store,
        actor=actor,
        path=path,
        header=CSV_HEADER,
        row_kwargs=_row_kwargs,
        apply_row=_apply,
        audit_action="telemetry.ingest",
        audit_entity="telemetry_ingest",
        counter_names=("alerts_opened",),
        input_format=input_format,
        skip_invalid=skip_invalid,
        dry_run=dry_run,
    )
