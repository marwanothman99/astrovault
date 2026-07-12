"""Throughput measurements and their trend.

One measurement per instrument, filter, and date: end-to-end
throughput in basis points, the photometric zeropoint in
milli-magnitudes (the magnitude giving one electron per second), and
optionally the extinction in milli-magnitudes per airmass measured
with it. Recording returns the drift against the previous measurement
of the same instrument and filter — delta in basis points and
relative drift in basis points, exact round-half-even — and the trend
report judges every instrument/filter pair's latest drift, exiting 1
while any decline exceeds the declared tolerance. A pair with a
single measurement has no drift and does not fail the report; it is
reported with nulls so its youth is visible.

The trend judges only the latest pair per instrument and filter:
a decline followed by a recovery — the usual signature of a
recoat or a filter change — passes again, while the full history
stays in the list for anyone auditing when the step happened.
Drift is relative, in basis points of the previous measurement,
rounded half-to-even so a long run of small steps does not drift
systematically in one direction. A retired instrument takes no
new measurements, and a second measurement for one instrument,
filter, and date is a conflict: two photometric answers for one
night cannot both be the record the exposure calculator trusts.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.errors import conflict, state
from astrovault.facility_common import optional_parent, partial_report
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date
from astrovault.vocab_registry import EXPOSURE_FILTERS


def enrich_throughput(row: Row) -> Row:
    """Attach zeropoint/extinction decimal text beside milli-units."""
    row["zeropoint"] = vn.format_milli(int(row["zeropoint_milli_mag"]))
    extinction = row["extinction_milli_mag_per_airmass"]
    row["extinction"] = vn.format_milli(int(extinction)) if extinction is not None else None
    return row


def drift_bps(previous_bps: int, current_bps: int) -> int:
    """Relative change in basis points, exact round-half-even."""
    return vn.round_half_even_div((current_bps - previous_bps) * 10_000, previous_bps)


def _previous(store: Store, row: Row) -> Row | None:
    return store.query_one(
        "SELECT * FROM throughput_measurements WHERE instrument_code = ? "
        "AND filter_name = ? AND measured_on < ? "
        "ORDER BY measured_on DESC, id DESC LIMIT 1",
        (row["instrument_code"], row["filter_name"], row["measured_on"]),
    )


def _with_drift(store: Store, row: Row) -> Row:
    enrich_throughput(row)
    previous = _previous(store, row)
    if previous is None:
        row["previous_measured_on"] = None
        row["delta_throughput_bps"] = None
        row["drift_bps"] = None
        row["zeropoint_delta_milli_mag"] = None
        row["days_since_previous"] = None
        return row
    row["previous_measured_on"] = previous["measured_on"]
    row["delta_throughput_bps"] = int(row["throughput_bps"]) - int(previous["throughput_bps"])
    row["drift_bps"] = drift_bps(int(previous["throughput_bps"]), int(row["throughput_bps"]))
    row["zeropoint_delta_milli_mag"] = int(row["zeropoint_milli_mag"]) - int(
        previous["zeropoint_milli_mag"]
    )
    row["days_since_previous"] = (
        parse_date(str(row["measured_on"]), "measured_on")
        - parse_date(str(previous["measured_on"]), "measured_on")
    ).days
    return row


def record_throughput(
    store: Store,
    *,
    actor: str,
    instrument_code: str,
    filter_name: str,
    measured_on: str,
    throughput_bps: int,
    zeropoint: str | int | None = None,
    zeropoint_milli_mag: int | None = None,
    extinction: str | int | None = None,
    extinction_milli_mag_per_airmass: int | None = None,
    notes: str = "",
) -> Row:
    actor = vt.require_actor(actor)
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    filter_name = vt.require_choice(filter_name, EXPOSURE_FILTERS, "filter_name")
    measured = parse_date(measured_on, "measured_on").isoformat()
    values: dict[str, object] = {
        "instrument_code": instrument_code,
        "filter_name": filter_name,
        "measured_on": measured,
        "throughput_bps": vn.require_int(
            throughput_bps, "throughput_bps", minimum=1, maximum=10_000
        ),
        "zeropoint_milli_mag": vn.parse_exact_bounded(
            zeropoint,
            zeropoint_milli_mag,
            vn.parse_decimal_milli,
            "zeropoint",
            minimum=0,
            maximum=vo.THROUGHPUT_MAX_ZEROPOINT_MILLI_MAG,
        ),
        "extinction_milli_mag_per_airmass": (
            vn.parse_exact_bounded(
                extinction,
                extinction_milli_mag_per_airmass,
                vn.parse_decimal_milli,
                "extinction",
                minimum=0,
                maximum=vo.MAX_EXTINCTION_MILLI_MAG_PER_AIRMASS,
            )
            if extinction is not None or extinction_milli_mag_per_airmass is not None
            else None
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["status"] == "retired":
            raise state(
                "instrument_retired",
                f"instrument {instrument_code} is retired; it takes no " "throughput measurements",
            )
        duplicate = store.query_one(
            "SELECT id FROM throughput_measurements WHERE instrument_code = ? "
            "AND filter_name = ? AND measured_on = ?",
            (instrument_code, filter_name, measured),
        )
        if duplicate is not None:
            raise conflict(
                "throughput_measurement_exists",
                f"instrument {instrument_code} already has a {filter_name} "
                f"throughput measurement on {measured}",
            )
        row = insert_audited_row(
            store,
            "throughput_measurements",
            values,
            actor,
            "throughput.record",
            instrument=instrument_code,
            filter=filter_name,
            measured_on=measured,
            throughput_bps=values["throughput_bps"],
        )
        return _with_drift(store, row)


def get_throughput(store: Store, measurement_id: int) -> Row:
    row = fetch_by_id(
        store, "throughput_measurements", vn.require_id(measurement_id, "id"), "throughput"
    )
    return _with_drift(store, row)


def latest_throughput(store: Store, instrument_code: str, filter_name: str) -> Row | None:
    """The newest measurement for an instrument/filter, or None."""
    return store.query_one(
        "SELECT * FROM throughput_measurements WHERE instrument_code = ? "
        "AND filter_name = ? ORDER BY measured_on DESC, id DESC LIMIT 1",
        (instrument_code, filter_name),
    )


list_throughput = child_lister(
    "throughput_measurements",
    "measured_on DESC, id DESC",
    (("instrument_code", None), ("filter_name", EXPOSURE_FILTERS)),
    parent=("instrument_code", "instruments", "instrument"),
    enrich=enrich_throughput,
)


def throughput_trend_report(
    store: Store,
    *,
    instrument_code: str | None = None,
    filter_name: str | None = None,
    max_decline_bps: int = vo.THROUGHPUT_DEFAULT_MAX_DECLINE_BPS,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Latest-vs-previous drift per pair; partial while a decline bites."""
    tolerance = vn.require_int(max_decline_bps, "max_decline_bps", minimum=0, maximum=10_000)
    instrument_code = optional_parent(
        store, instrument_code, "instrument_code", "instruments", "instrument"
    )
    filter_name = vt.optional_choice(filter_name, EXPOSURE_FILTERS, "filter_name")
    rows = store.query(
        "SELECT * FROM (SELECT *, ROW_NUMBER() OVER ("
        "PARTITION BY instrument_code, filter_name "
        "ORDER BY measured_on DESC, id DESC) AS rank "
        "FROM throughput_measurements "
        "WHERE (:instrument IS NULL OR instrument_code = :instrument) "
        "AND (:filter IS NULL OR filter_name = :filter)) "
        "WHERE rank <= 2 ORDER BY instrument_code, filter_name, rank",
        {"instrument": instrument_code, "filter": filter_name},
    )
    pairs: dict[tuple[str, str], list[Row]] = {}
    for row in rows:
        pairs.setdefault((str(row["instrument_code"]), str(row["filter_name"])), []).append(row)
    records: list[Row] = []
    for (instrument, filter_label), ranked in sorted(pairs.items()):
        latest = enrich_throughput(ranked[0])
        latest.pop("rank", None)
        previous = ranked[1] if len(ranked) > 1 else None
        if previous is not None:
            previous.pop("rank", None)
        drift = (
            drift_bps(int(previous["throughput_bps"]), int(latest["throughput_bps"]))
            if previous is not None
            else None
        )
        records.append(
            {
                "instrument_code": instrument,
                "filter_name": filter_label,
                "measured_on": latest["measured_on"],
                "throughput_bps": latest["throughput_bps"],
                "zeropoint_milli_mag": latest["zeropoint_milli_mag"],
                "extinction_milli_mag_per_airmass": latest["extinction_milli_mag_per_airmass"],
                "previous_measured_on": previous["measured_on"] if previous else None,
                "previous_throughput_bps": previous["throughput_bps"] if previous else None,
                "delta_throughput_bps": (
                    int(latest["throughput_bps"]) - int(previous["throughput_bps"])
                    if previous
                    else None
                ),
                "drift_bps": drift,
                "decline_exceeds_tolerance": drift is not None and drift < -tolerance,
            }
        )
    records.sort(
        key=lambda item: (
            item["drift_bps"] is None,
            int(item["drift_bps"]) if item["drift_bps"] is not None else 0,
            str(item["instrument_code"]),
            str(item["filter_name"]),
        )
    )
    declining = sum(1 for item in records if item["decline_exceeds_tolerance"])
    return partial_report(
        declining == 0,
        records,
        limit,
        offset,
        instrument_code=instrument_code,
        filter_name=filter_name,
        max_decline_bps=tolerance,
        pairs=len(records),
        declining_pairs=declining,
    )
