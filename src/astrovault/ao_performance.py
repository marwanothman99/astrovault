"""AO performance rows: measured correction quality, exact units.

One row is one measurement instant on one AO system: Strehl ratio in
basis points, residual wavefront rms in nanometres, seeing in
milli-arcseconds, guide-star magnitude in milli-magnitudes, whether
the loop was closed, and the science wavelength when the operator
states it. When a wavelength is stated the row also reports the
Maréchal-predicted Strehl for its residual and the measured-minus-
predicted delta, so a system consistently beating or missing its
own residual arithmetic is visible in the record rather than in a
spreadsheet. The prediction is an approximation and is labelled
with its reliability flag; the measured Strehl is the record.

Rows are unique per system and instant. Two measurements at one
timestamp with different numbers are a contradiction the operator
must resolve before recording, not a pair of rows a later average
silently blends. Recording is allowed whatever the system's status:
performance during maintenance is exactly the evidence a
recommissioning decision reads, and an offline system's last rows
remain its history. Loop-closed is a stated boolean, never inferred
from the Strehl value -- a closed loop can perform badly and an open
loop can look good in excellent seeing, and conflating the two
would corrupt the closure-fraction aggregate sessions report.

Aggregates are exact: counts and sums are integers, the mean Strehl
and mean residual round half-even to the stated unit, and the loop
closure fraction floors to basis points so it never rounds up into
a threshold it has not reached. An empty window reports null means,
not zeros: no measurement is not a measurement of zero.

Why measured and predicted ride together
---------------------------------------
A performance row that states its wavelength can be checked against
its own residual arithmetic, and the delta is often the most
interesting number on the row. A system consistently beating the
Maréchal prediction may have a residual estimator that overstates
error, or a Strehl measurement flattered by a narrowband filter; a
system consistently missing it may carry non-common-path aberration
the wavefront sensor never sees. Neither diagnosis is available if
the prediction lives only in a calculator the operator must remember
to run. Storing neither the prediction nor the delta keeps the row
honest if the model is ever revised: the measurement is history, the
comparison is interpretation, and only the first is persisted.

Seeing and guide magnitude are context, not decoration
------------------------------------------------------
Strehl without seeing cannot be compared between nights, and Strehl
without guide-star magnitude cannot be compared between targets,
because measurement noise grows as the guide star fades. Recording
both beside every row is what makes the aggregate means meaningful
rather than merely computable. The fields are required for that
reason: an optional context field is absent exactly on the rushed
nights whose rows most need explaining later.

Duplicate instants are refused, not merged
------------------------------------------
Two rows for one system at one instant cannot both describe the
loop, and merging them would invent a third measurement nobody
took. Refusing forces the operator to decide which row is the
correction and state it as such through the audit trail. The unique
constraint repeats the rule in the schema so an import path that
bypasses the domain still cannot create the ambiguity.

List order is newest first
--------------------------
Performance lists read backwards from the latest row, because the
operator's question is almost always "what is it doing now, and
what did it just do". Aggregates, by contrast, are order-blind by
construction. The list cap follows the registry-wide paging
contract, so a season of rows is walked in pages rather than
dumped in one payload.

Seeing is recorded, not judged
------------------------------
The registry stores seeing beside every performance row without
grading it against thresholds; conditions evaluation belongs to
the site-threshold machinery that already governs run starts.
Duplicating a seeing judgement here would create a second opinion
about the same sky, and second opinions about weather help nobody
at the console.

Residual is nanometres, never microns
-------------------------------------
Wavefront residuals live in the tens to hundreds of nanometres, so
nanometre integers state them without decimals and without the
micron conversions that invite factor-of-a-thousand errors.
Budgets, model inputs, and measured rows share the unit, making
every comparison in the domain a direct integer comparison.

Guide magnitude context travels with the row
-------------------------------------------
The magnitude recorded is the one at measurement time, which for a
laser star reflects return flux conditions that night. Later
registry corrections do not rewrite it, preserving the context the
measurement was actually taken under.

Wavelength is optional because not every row has one
----------------------------------------------------
Broadband performance rows may have no single science wavelength;
the prediction fields then report null rather than assuming a band.
Assuming H band silently would manufacture deltas from nothing.

Rows are immutable once recorded
--------------------------------
A wrong row is corrected through the audit-visible path the
registry provides for measurements, never by silent edit.

Seeing bounds span superb to hopeless
-------------------------------------
Rows outside them are unit errors, and are refused as such.

Delta sign is measured minus predicted
--------------------------------------
Positive beats the model; negative misses it.

Context fields are required
---------------------------
Seeing and guide magnitude make rows comparable between nights
and between targets; optional context is absent exactly when it is
needed most, so both are required on every row.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_common import require_flag
from astrovault.ao_model import marechal_reliable, predicted_strehl_bps
from astrovault.errors import conflict
from astrovault.exact_quantities import (
    echo_scaled,
    format_bps_percent,
    milli_quantity,
    reject_unknown_fields,
    scaled_quantity,
)
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, require_minute_aligned

_ECHOES = {
    "strehl_bps": ("strehl_percent", format_bps_percent),
    "seeing_milli_arcsec": ("seeing_arcsec", vn.format_milli),
    "guide_star_magnitude_milli": ("guide_star_magnitude", vn.format_milli),
}

QUANTITY_FIELDS = (
    "strehl_percent",
    "strehl_bps",
    "seeing_arcsec",
    "seeing_milli_arcsec",
    "guide_star_magnitude",
    "guide_star_magnitude_milli",
)


def enrich_performance(row: Row) -> Row:
    """Decimal echoes, boolean loop state, and Maréchal comparison."""
    echo_scaled(row, _ECHOES)
    row["loop_closed"] = bool(row["loop_closed"])
    wavelength = row.get("wavelength_nm")
    if wavelength is not None:
        predicted = predicted_strehl_bps(int(row["residual_rms_nm"]), int(wavelength))
        row["predicted_strehl_bps"] = predicted
        row["strehl_delta_bps"] = int(row["strehl_bps"]) - predicted
        row["marechal_reliable"] = marechal_reliable(int(row["residual_rms_nm"]), int(wavelength))
    else:
        row["predicted_strehl_bps"] = None
        row["strehl_delta_bps"] = None
        row["marechal_reliable"] = None
    return row


def record_performance(
    store: Store,
    *,
    actor: str,
    ao_system_code: str,
    recorded_at: str,
    residual_rms_nm: int,
    loop_closed: bool = False,
    wavelength_nm: int | None = None,
    notes: str = "",
    **quantities: object,
) -> Row:
    """Record one measured performance row, audited."""
    actor, ao_system_code = vt.require_actor_code(actor, ao_system_code, "ao_system_code")
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    recorded = require_minute_aligned(parse_datetime(recorded_at, "recorded_at"), "recorded_at")
    values: dict[str, object] = {
        "ao_system_code": ao_system_code,
        "recorded_at": format_datetime(recorded),
        "strehl_bps": scaled_quantity(
            quantities,
            "strehl_percent",
            "strehl_bps",
            (va.MIN_STREHL_BPS, va.MAX_STREHL_BPS),
            vn.parse_percent_bps,
        ),
        "residual_rms_nm": vn.require_int(
            residual_rms_nm,
            "residual_rms_nm",
            minimum=va.MIN_RESIDUAL_NM,
            maximum=va.MAX_RESIDUAL_NM,
        ),
        "seeing_milli_arcsec": milli_quantity(
            quantities,
            "seeing_arcsec",
            "seeing_milli_arcsec",
            (va.MIN_SEEING_MILLI_ARCSEC, va.MAX_SEEING_MILLI_ARCSEC),
        ),
        "guide_star_magnitude_milli": milli_quantity(
            quantities,
            "guide_star_magnitude",
            "guide_star_magnitude_milli",
            (va.MIN_MAGNITUDE_MILLI, va.MAX_MAGNITUDE_MILLI),
        ),
        "loop_closed": 1 if require_flag(loop_closed, "loop_closed") else 0,
        "wavelength_nm": vn.optional_int(
            wavelength_nm,
            "wavelength_nm",
            minimum=va.MIN_WAVELENGTH_NM,
            maximum=va.MAX_WAVELENGTH_NM,
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("ao_systems", ao_system_code, "ao_system")
        duplicate = store.query_one(
            "SELECT id FROM ao_performance WHERE ao_system_code = ? AND recorded_at = ?",
            (ao_system_code, values["recorded_at"]),
        )
        if duplicate is not None:
            raise conflict(
                "ao_performance_exists",
                f"ao system {ao_system_code} already has a performance row "
                f"at {values['recorded_at']}",
            )
        row = insert_audited_row(
            store,
            "ao_performance",
            values,
            actor,
            "ao_performance.record",
            ao_system_code=ao_system_code,
            recorded_at=values["recorded_at"],
        )
        return enrich_performance(row)


def get_performance(store: Store, performance_id: int) -> Row:
    """One performance row by id, enriched."""
    return enrich_performance(
        fetch_by_id(store, "ao_performance", vn.require_id(performance_id, "id"), "ao_performance")
    )


list_performance = child_lister(
    "ao_performance",
    "recorded_at DESC, id DESC",
    (("ao_system_code", None),),
    parent=("ao_system_code", "ao_systems", "ao_system"),
    enrich=enrich_performance,
)


def performance_aggregate(
    store: Store,
    ao_system_code: str,
    *,
    starts_at: str | None = None,
    ends_at: str | None = None,
) -> dict[str, object]:
    """Exact aggregates over one system's rows in a half-open window.

    The window is ``[starts_at, ends_at)``; either bound may be
    omitted. Means round half-even, the closure fraction floors,
    and an empty window reports null means and null extremes.
    """
    row = store.query_one(
        "SELECT COUNT(*) AS rows_count, "
        "COALESCE(SUM(strehl_bps), 0) AS strehl_total_bps, "
        "COALESCE(SUM(residual_rms_nm), 0) AS residual_total_nm, "
        "COALESCE(SUM(loop_closed), 0) AS loop_closed_rows, "
        "MAX(strehl_bps) AS best_strehl_bps, MIN(strehl_bps) AS worst_strehl_bps "
        "FROM ao_performance WHERE ao_system_code = ? "
        "AND (? IS NULL OR recorded_at >= ?) AND (? IS NULL OR recorded_at < ?)",
        (ao_system_code, starts_at, starts_at, ends_at, ends_at),
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    count = int(row["rows_count"])
    closed = int(row["loop_closed_rows"])
    return {
        "performance_rows": count,
        "strehl_total_bps": int(row["strehl_total_bps"]),
        "mean_strehl_bps": (
            vn.round_half_even_div(int(row["strehl_total_bps"]), count) if count else None
        ),
        "mean_residual_rms_nm": (
            vn.round_half_even_div(int(row["residual_total_nm"]), count) if count else None
        ),
        "loop_closed_rows": closed,
        "loop_closure_bps": vn.share_bps(closed, count) if count else None,
        "best_strehl_bps": row["best_strehl_bps"],
        "worst_strehl_bps": row["worst_strehl_bps"],
    }
