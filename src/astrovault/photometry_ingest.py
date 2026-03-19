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

Row errors are data, not failure of the file
-------------------------------------------
A bulk ingest file from a pipeline will contain bad rows: a
target that was renamed, a filter spelled in a convention this
system does not admit, an instant before the instrument
existed. The ingest contract therefore treats row errors as
reportable data. By default the whole file is one transaction
and any bad row refuses the file, because a partially applied
night is hard to reason about; with ``--skip-invalid`` the good
rows apply and the report lists each failed row with its typed
error, exiting 1 so a driving script notices. Neither mode
ever guesses: a row that cannot be interpreted exactly is a
failed row, never a coerced one.

Formats
-------
CSV carries the header the export side writes, so a file can
round-trip; JSON-lines carries the same fields with the exact
integer spellings available beside the decimal ones. Both feed
the same row validator the single-record command uses, so bulk
and interactive recording cannot drift in what they accept --
the classic bulk-import bug where the importer admits what the
form refuses is designed out by sharing the creator itself,
not merely its validation helpers.

Dry runs
--------
A dry run validates every row against the current database
state, including duplicate detection, and writes nothing. It
exists so an operator can check a large file before committing
a night to it, and its report uses the same shape as a real
run with ``would_apply`` in place of ``applied``, so scripts
parse one contract.

Idempotence is the pipeline's friend
-----------------------------------
Re-ingesting a file that was already applied produces
duplicate conflicts per row, reported as such, rather than
doubling the night. A pipeline that crashes after applying and
retries therefore converges: the retry reports every row as a
duplicate, exits 1, and the operator can see that the night is
already in. Silent doubling would halve apparent uncertainties
and corrupt every statistic downstream.

Headers are contracts
---------------------
The CSV header is the export header, field for field, so a
file produced by one Astrovault instance ingests into another and
a spreadsheet round-trip preserves meaning. A header that does
not match is an envelope error, exit 2, before any row is
judged: guessing column meanings from position is how a
magnitude column becomes an uncertainty column for a whole
season.

Envelope errors versus row errors
---------------------------------
A file that cannot be parsed at all -- wrong header, malformed
JSON -- is an envelope error, exit 2, because the invocation
is wrong. A file that parses but contains bad rows is a row
report, exit 1 under skip-invalid. The distinction tells a
pipeline whether to fix its exporter or its data.

Skip-invalid is explicit
-----------------------
Applying the good rows of a flawed file happens only when the
operator asks with ``--skip-invalid``, and the report lists
every skipped row. The default refuses the file whole, because
a partially applied night should be a decision, not an
accident of error handling.

Digit-string ids are accepted
-----------------------------
CSV rows carry every field as text, so an exposure id arriving
as digits is converted exactly, while a non-digit id is a row
shape refusal. The conversion is integer parsing, never float,
so large ids survive intact.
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
