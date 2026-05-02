"""Citation snapshots: dated counts from named sources.

Counts from different indexes disagree, so the source is part of the
fact: each snapshot names its source and instant, snapshots are
time-ordered per publication, and a falling count is a correction
that must say why (merged duplicate records, a retracted citing
paper) rather than a silent edit. The publication row's stored
``citation_count`` moves to the latest snapshot in the same
transaction, keeping set-based totals honest.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_publications as vp
from astrovault.errors import state
from astrovault.registry_list import paged_table
from astrovault.registry_write import insert_audited_row, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, utc_now


def record_citations(
    store: Store,
    *,
    actor: str,
    code: str,
    citation_count: int,
    source: str,
    recorded_at: str | None = None,
    correction_reason: str = "",
    notes: str = "",
) -> Row:
    """Record one citation snapshot and move the stored count to it.

    Snapshots are time-ordered per publication. A count below the
    current one is a correction and must carry its reason; an equal
    or rising count needs none.
    """
    actor, code = vt.require_actor_code(actor, code)
    count = vn.require_int(
        citation_count, "citation_count", minimum=0, maximum=vp.MAX_CITATION_COUNT
    )
    source = vt.require_choice(source, vp.CITATION_SOURCES, "source")
    moment = parse_datetime(recorded_at, "recorded_at") if recorded_at else utc_now()
    correction = vt.optional_text(correction_reason, "correction_reason", max_length=1000)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        row = store.fetch("publications", code, "publication")
        latest = store.query_one(
            "SELECT recorded_at FROM citation_snapshots WHERE publication_code = ? "
            "ORDER BY recorded_at DESC, id DESC LIMIT 1",
            (code,),
        )
        if latest is not None and format_datetime(moment) < str(latest["recorded_at"]):
            raise state(
                "snapshot_out_of_order",
                f"citation snapshot at {format_datetime(moment)} is before the "
                f"latest snapshot at {latest['recorded_at']} for publication {code}",
            )
        current = int(row["citation_count"])
        if count < current and not correction:
            raise state(
                "citation_decrease_needs_correction",
                f"citation count for {code} would fall from {current} to {count}; "
                "give a correction reason",
            )
        snapshot = insert_audited_row(
            store,
            "citation_snapshots",
            {
                "publication_code": code,
                "recorded_at": format_datetime(moment),
                "citation_count": count,
                "source": source,
                "correction_reason": correction,
                "notes": notes,
            },
            actor,
            "citation_snapshot.record",
            publication_code=code,
            citation_count=count,
            source=source,
        )
        update_row(store, "publications", code, {"citation_count": count})
        snapshot["previous_citation_count"] = current
        snapshot["delta"] = count - current
        return snapshot


def list_citation_snapshots(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """One publication's snapshots, newest first; publication verified."""
    code = vt.require_code(code)
    store.fetch("publications", code, "publication")
    return paged_table(
        store,
        "citation_snapshots",
        where="WHERE publication_code = :code",
        params={"code": code},
        order_by="recorded_at DESC, id DESC",
        page=(limit, offset),
    )
