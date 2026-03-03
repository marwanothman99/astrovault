"""Bulk photometry ingest from CSV or JSON-lines files.

Row semantics are the shared ingest contract (see
``ingest_common``): savepoint per row, whole-file rollback by
default, ``skip_invalid`` partial commit, ``dry_run`` validation
only, envelope errors exit 2, and exit 1 whenever any row fails.

CSV header is exactly ``target,observed_at,filter,magnitude,
uncertainty,instrument,exposure_id,quality,airmass`` (the last
three may be blank; quality defaults to ``good``). JSON lines
are objects with the same field names, where ``magnitude``,
``uncertainty``, and ``airmass`` may be decimal text or integers
and ``magnitude_milli``/``uncertainty_milli``/``airmass_milli``
state exact milli-units instead. Every row goes through
:func:`photometry_points.record_point`, so bulk and single
writes cannot drift: a duplicate instant is a row conflict in
both paths.
"""

from __future__ import annotations

from astrovault import photometry_points
from astrovault.errors import refuse
from astrovault.ingest_common import INGEST_FORMATS, IngestSpec, check_row_fields, ingester
from astrovault.store import Store

CSV_HEADER = (
    "target",
    "observed_at",
    "filter",
    "magnitude",
    "uncertainty",
    "instrument",
    "exposure_id",
    "quality",
    "airmass",
)
_FIELDS = frozenset(
    {
        "target",
        "observed_at",
        "filter",
        "magnitude",
        "magnitude_milli",
        "uncertainty",
        "uncertainty_milli",
        "instrument",
        "exposure_id",
        "quality",
        "airmass",
        "airmass_milli",
        "notes",
    }
)

__all__ = ["CSV_HEADER", "INGEST_FORMATS", "ingest_points"]


def _text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise refuse("ingest_row_shape", f"{field} must be non-empty text")
    return value


def _decimal(row: dict[str, object], field: str) -> str | int | None:
    value = row.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str | int) or isinstance(value, bool):
        raise refuse("ingest_row_shape", f"{field} must be decimal text or an integer")
    return value


def _exact(row: dict[str, object], field: str) -> int | None:
    value = row.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise refuse("ingest_row_shape", f"{field} must be an integer")
    return value


def _row_kwargs(raw: object) -> dict[str, object]:
    """Validate one parsed row's shape into record_point kwargs."""
    row = check_row_fields(raw, _FIELDS)
    exposure = row.get("exposure_id")
    if exposure == "":
        exposure = None
    if isinstance(exposure, str) and exposure.isdigit():
        exposure = int(exposure)
    if exposure is not None and (not isinstance(exposure, int) or isinstance(exposure, bool)):
        raise refuse("ingest_row_shape", "exposure_id must be an integer")
    quality = row.get("quality") or "good"
    if not isinstance(quality, str):
        raise refuse("ingest_row_shape", "quality must be text")
    notes = row.get("notes") or ""
    if not isinstance(notes, str):
        raise refuse("ingest_row_shape", "notes must be text")
    return {
        "target_code": _text(row, "target"),
        "observed_at": _text(row, "observed_at"),
        "filter_name": _text(row, "filter"),
        "magnitude": _decimal(row, "magnitude"),
        "magnitude_milli": _exact(row, "magnitude_milli"),
        "uncertainty": _decimal(row, "uncertainty"),
        "uncertainty_milli": _exact(row, "uncertainty_milli"),
        "instrument_code": _text(row, "instrument"),
        "exposure_id": exposure,
        "quality": quality,
        "airmass": _decimal(row, "airmass"),
        "airmass_milli": _exact(row, "airmass_milli"),
        "notes": notes,
    }


def _apply(store: Store, actor: str, kwargs: dict[str, object]) -> dict[str, int]:
    photometry_points.record_point(store, actor=actor, **kwargs)  # type: ignore[arg-type]
    return {}


ingest_points = ingester(
    IngestSpec(
        header=CSV_HEADER,
        row_kwargs=_row_kwargs,
        apply_row=_apply,
        audit_action="photometry.ingest",
        audit_entity="photometry_ingest",
    )
)
