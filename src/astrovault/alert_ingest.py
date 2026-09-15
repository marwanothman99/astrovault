"""Bulk alert-packet ingest from CSV or JSON-lines files.

Row semantics are the shared ingest contract (see
``ingest_common``): savepoint per row, whole-file rollback by
default, ``skip_invalid`` partial commit, ``dry_run``
validation only, envelope errors exit 2, and exit 1 whenever
any row fails. Duplicates are not row failures: a re-sent
packet is stored as a duplicate and counted in the report's
``duplicates`` counter, because the feed re-sending itself is
a fact to record, not a file to refuse. ``promoted`` and
``rejected`` count the auto-promote decisions applied.

The file format must match the stream's declared format: a
CSV file offered to a json-lines stream is an envelope error
before any row is judged, since the stream declaration is the
operator's statement of what that feed sends. CSV header is
exactly ``external_id,received_at,ra_deg,dec_deg,magnitude,
classification,score_bps,payload`` (magnitude, classification,
and payload may be blank). JSON lines are objects with the
same fields, where position may instead arrive as ``ra``/``dec``
sexagesimal text or ``ra_microarcsec``/``dec_microarcsec``
exact integers, and magnitude as ``magnitude_milli``. A row
without an explicit payload is hashed over its canonical JSON
spelling, so re-ingesting the same file produces the same
payload hashes. Every row goes through
:func:`alert_packets.record_packet`, so bulk and single writes
cannot drift.
Files are rehearsals until applied
---------------------------------
Ingest follows the shared bulk contract: the envelope is
judged before any row (a file whose format disagrees with the
stream declaration is refused whole, because row-level errors
against the wrong grammar would be noise), each row is judged
independently, and ``--skip-invalid`` trades completeness for
progress explicitly. ``--dry-run`` runs the same judgement
without writing, so an operator can see the duplicate and
rejection counts a feed file would produce before committing
to them.

Duplicates are outcomes, not failures
-------------------------------------
A duplicate row was understood, stored, and counted; failing
the file for it would punish the operator for feed behaviour
and hide the very count that describes that behaviour. The
report therefore separates applied, duplicate, promoted, and
rejected rows, and only genuinely invalid rows drive the
partial-failure exit code.
Row grammar is strict on purpose. A CSV header that differs
from the declared columns is refused before rows are judged,
and unknown JSON keys fail their row, because a feed that
renames a field should break loudly at ingest rather than
arrive as packets with silently defaulted scores. Sexagesimal
and exact-unit spellings are accepted beside decimal degrees
so a provider's native format need not be pre-converted by
hand, with the conversion error that hand work invites.
"""

from __future__ import annotations

import json

from astrovault import alert_packets
from astrovault.coordinates import SkyPosition
from astrovault.errors import refuse
from astrovault.ingest_common import (
    INGEST_FORMATS,
    IngestSpec,
    check_row_fields,
    ingester,
    resolve_format,
    row_decimal,
    row_exact,
    row_int,
    row_optional_text,
    row_text,
)
from astrovault.store import Store
from astrovault.validation_text import require_actor, require_code

CSV_HEADER = (
    "external_id",
    "received_at",
    "ra_deg",
    "dec_deg",
    "magnitude",
    "classification",
    "score_bps",
    "payload",
)
_FIELDS = frozenset(
    {
        "external_id",
        "received_at",
        "ra_deg",
        "dec_deg",
        "ra",
        "dec",
        "ra_microarcsec",
        "dec_microarcsec",
        "magnitude",
        "magnitude_milli",
        "classification",
        "score_bps",
        "payload",
        "notes",
    }
)
_FORMAT_MAP = {"json-lines": "jsonl", "csv": "csv"}

__all__ = ["CSV_HEADER", "INGEST_FORMATS", "ingest_packets"]


def _row_kwargs(raw: object) -> dict[str, object]:
    """Validate one parsed row's shape into record_packet kwargs."""
    row = check_row_fields(raw, _FIELDS)
    payload = row_optional_text(row, "payload")
    if not payload:
        payload = json.dumps(row, sort_keys=True, default=str)
    return {
        "external_id": row_text(row, "external_id"),
        "received_at": row_text(row, "received_at"),
        "position": SkyPosition(
            ra_deg=row_decimal(row, "ra_deg"),
            dec_deg=row_decimal(row, "dec_deg"),
            ra_sexagesimal=row_optional_text(row, "ra") or None,
            dec_sexagesimal=row_optional_text(row, "dec") or None,
            ra_microarcsec=row_exact(row, "ra_microarcsec"),
            dec_microarcsec=row_exact(row, "dec_microarcsec"),
        ),
        "magnitude": row_decimal(row, "magnitude"),
        "magnitude_milli": row_exact(row, "magnitude_milli"),
        "classification": row_optional_text(row, "classification"),
        "score_bps": row_int(row, "score_bps", default=0),
        "payload": payload,
        "notes": row_optional_text(row, "notes"),
    }


def ingest_packets(
    store: Store,
    *,
    actor: str,
    stream_code: str,
    path: str,
    input_format: str | None = None,
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Ingest one file into one declared stream; see module docstring."""
    actor = require_actor(actor)
    stream_code = require_code(stream_code, "stream_code")
    stream = store.fetch("alert_streams", stream_code, "alert_stream")
    fmt = resolve_format(path, input_format)
    if _FORMAT_MAP[str(stream["format"])] != fmt:
        raise refuse(
            "stream_format_mismatch",
            f"stream {stream_code} declares {stream['format']} but the file is {fmt}",
        )

    def apply(store_: Store, actor_: str, kwargs: dict[str, object]) -> dict[str, int]:
        row = alert_packets.record_packet(
            store_,
            actor=actor_,
            stream_code=stream_code,
            **kwargs,  # type: ignore[arg-type]
        )
        status = str(row["status"])
        return {
            "duplicates": int(status == "duplicate"),
            "promoted": int(status == "promoted"),
            "rejected": int(status == "rejected"),
        }

    ingest = ingester(
        IngestSpec(
            header=CSV_HEADER,
            row_kwargs=_row_kwargs,
            apply_row=apply,
            audit_action="alert_packet.ingest",
            audit_entity="alert_packet_ingest",
            counter_names=("duplicates", "promoted", "rejected"),
        )
    )
    report = ingest(
        store,
        actor=actor,
        path=path,
        input_format=fmt,
        skip_invalid=skip_invalid,
        dry_run=dry_run,
    )
    report["stream_code"] = stream_code
    return report
