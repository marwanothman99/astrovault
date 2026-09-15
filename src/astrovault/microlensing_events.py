"""Microlensing events: stated PSPL parameters and predictions.

One row is one candidate event with its point-lens parameters
in exact integers (see ``vocab_microlensing`` and
``microlensing_model``), an exact sky position, and optional
links to the catalogue target, the transient event it was
promoted from, and the alert packet that announced it. The
position is stated explicitly even when a target is named:
target catalogue positions are legacy float degrees, and an
event position that silently inherited them would claim an
exactness it does not have. When an alert packet is named and
already promoted, its transient is adopted unless a different
one is stated, which is a conflict -- two provenances for one
event is a data error, not a choice to paper over.

Parameters may be corrected by update as better fits land;
the audit trail keeps the previous set visible. Prediction
and threshold reports state the model approximation in every
payload. A false-alarm event still predicts (the numbers are
how the false alarm was judged) but exits partial.
Stated parameters, not derived ones
-----------------------------------
An event row records a fit somebody stated -- usually the
survey's -- in exact integer units, so the stored solution is
the solution that was declared, not a float rounding of it.
Corrections replace individual parameters and the audit trail
keeps the earlier statement visible; status moves separately
because a better fit does not change whether the peak has
passed. The position is always stated explicitly: inheriting
a target's legacy float coordinates would silently mix
precisions in a table whose other quantities are exact.

Links carry provenance
----------------------
An event may name the alert packet that announced it and the
transient it was promoted to. When the packet already promoted,
its transient is adopted rather than duplicated, and stating a
different one is a conflict -- two transients for one event is
exactly the bookkeeping error the link exists to prevent.
Status is a claim about the event, not the fit. Ongoing means
the peak is still worth chasing, peak-passed means the decline
is the science now, completed closes the story, and
false-alarm condemns it while keeping the record -- deleting a
false alarm would invite the next survey packet to recreate it
as new. A false alarm may return to ongoing when better data
revives it; a completed event may not, because completion is
the statement that the campaign ended.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_microlensing as vm
from astrovault.coordinates import SkyPosition, enrich_sky_position, resolve_sky_position
from astrovault.errors import conflict, refuse
from astrovault.microlensing_model import (
    MicrolensingParams,
    baseline_magnitude_milli,
    magnification,
    peak_magnitude_milli,
)
from astrovault.microlensing_time import datetime_to_mjd, mjd_to_datetime_text
from astrovault.photometry_common import parse_magnitude
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    coded_values,
    fetch_by_id,
    require_changes,
)
from astrovault.store import Row, Store


def params_of(row: Row) -> MicrolensingParams:
    """Stored exact integers as the model parameter set."""
    return MicrolensingParams(
        t0_micro_day=int(row["t0_micro_day"]),
        u0_micro=int(row["u0_micro"]),
        te_milli_days=int(row["te_milli_days"]),
        source_magnitude_milli=int(row["source_magnitude_milli"]),
        blend_bps=int(row["blend_bps"]),
    )


def enrich_event(row: Row) -> Row:
    """Decimal spellings and peak/baseline magnitudes beside the row."""
    enrich_sky_position(row)
    params = params_of(row)
    row["t0_mjd"] = vn.format_micro(params.t0_micro_day)
    row["t0_at"] = mjd_to_datetime_text(params.t0_mjd)
    row["u0"] = vn.format_micro(params.u0_micro)
    row["te_days"] = vn.format_milli(params.te_milli_days)
    row["source_magnitude"] = vn.format_milli(params.source_magnitude_milli)
    row["blend_percent"] = vn.format_milli(params.blend_bps * 10)
    row["peak_magnitude_milli"] = peak_magnitude_milli(params)
    row["peak_magnitude"] = vn.format_milli(int(row["peak_magnitude_milli"]))
    row["baseline_magnitude_milli"] = baseline_magnitude_milli(params)
    row["baseline_magnitude"] = vn.format_milli(int(row["baseline_magnitude_milli"]))
    row["peak_magnification_milli"] = round(magnification(params.u0) * 1000)
    return row


_insert = inserter("microlensing_events", "microlensing_event", enrich=enrich_event)
get_event, list_events, set_event_status = entity_shapes(
    "microlensing_events",
    "microlensing_event",
    vm.EVENT_STATUSES,
    vm.EVENT_TRANSITIONS,
    ("code", "notes"),
    enrich=enrich_event,
    filters=(("target_code", None), ("transient_code", None)),
)


def _t0_value(t0: str | int | None, t0_micro_day: int | None, t0_at: str | None) -> int:
    """Peak epoch from MJD text, exact micro-days, or an instant."""
    given = [value is not None for value in (t0, t0_micro_day, t0_at)]
    if sum(given) != 1:
        raise refuse(
            "ambiguous_quantity" if any(given) else "blank_field",
            "give exactly one of t0 (MJD decimal), t0_micro_day, or t0_at",
        )
    if t0_at is not None:
        micro_day = round(datetime_to_mjd(vd.parse_datetime(t0_at, "t0_at")) * 1_000_000)
        return vn.require_int(
            micro_day, "t0", minimum=vm.MIN_T0_MICRO_DAY, maximum=vm.MAX_T0_MICRO_DAY
        )
    return vn.parse_exact_bounded(
        t0,
        t0_micro_day,
        vn.parse_decimal_micro,
        "t0",
        minimum=vm.MIN_T0_MICRO_DAY,
        maximum=vm.MAX_T0_MICRO_DAY,
    )


def _blend_value(blend: str | int | None, blend_bps: int | None) -> int:
    """Blend share from percent text or exact basis points."""
    return vn.parse_exact_bounded(
        blend,
        blend_bps,
        vn.parse_percent_bps,
        "blend",
        minimum=vm.MIN_BLEND_BPS,
        maximum=vm.MAX_BLEND_BPS,
        default=0,
    )


def _parameter_values(inputs: Mapping[str, object], *, required: bool) -> dict[str, object]:
    """Model parameters from decimal-or-exact spellings.

    With ``required`` every parameter must be stated (create);
    without it only stated parameters appear (update), where a
    parameter counts as stated when any of its spellings is.
    """
    values: dict[str, object] = {}

    def stated(*names: str) -> bool:
        return required or any(inputs.get(name) is not None for name in names)

    if stated("t0", "t0_micro_day", "t0_at"):
        t0_at = inputs.get("t0_at")
        if t0_at is not None and not isinstance(t0_at, str):
            raise refuse("invalid_datetime", "t0_at must be an ISO datetime")
        values["t0_micro_day"] = _t0_value(
            vn.spelling_text(inputs, "t0"), vn.spelling_exact(inputs, "t0_micro_day"), t0_at
        )
    if stated("u0", "u0_micro"):
        values["u0_micro"] = vn.parse_exact_bounded(
            vn.spelling_text(inputs, "u0"),
            vn.spelling_exact(inputs, "u0_micro"),
            vn.parse_decimal_micro,
            "u0",
            minimum=vm.MIN_U0_MICRO,
            maximum=vm.MAX_U0_MICRO,
        )
    if stated("te_days", "te_milli_days"):
        values["te_milli_days"] = vn.parse_exact_bounded(
            vn.spelling_text(inputs, "te_days"),
            vn.spelling_exact(inputs, "te_milli_days"),
            vn.parse_decimal_milli,
            "te_days",
            minimum=vm.MIN_TE_MILLI_DAYS,
            maximum=vm.MAX_TE_MILLI_DAYS,
        )
    if stated("source_magnitude", "source_magnitude_milli"):
        values["source_magnitude_milli"] = parse_magnitude(
            vn.spelling_text(inputs, "source_magnitude"),
            vn.spelling_exact(inputs, "source_magnitude_milli"),
            "source_magnitude",
        )
    if stated("blend", "blend_bps"):
        values["blend_bps"] = _blend_value(
            vn.spelling_text(inputs, "blend"), vn.spelling_exact(inputs, "blend_bps")
        )
    return values


PARAMETER_FIELDS = (
    "t0",
    "t0_micro_day",
    "t0_at",
    "u0",
    "u0_micro",
    "te_days",
    "te_milli_days",
    "source_magnitude",
    "source_magnitude_milli",
    "blend",
    "blend_bps",
)


def create_event(
    store: Store,
    *,
    actor: str,
    code: str,
    position: SkyPosition,
    target_code: str | None = None,
    transient_code: str | None = None,
    alert_packet_id: int | None = None,
    status: str = "ongoing",
    notes: str = "",
    **parameters: object,
) -> Row:
    """Record one microlensing event with stated parameters, audited."""
    actor, code = vt.require_actor_code(actor, code)
    target_code, transient_code = vt.optional_codes(
        target_code=target_code, transient_code=transient_code
    )
    alert_packet_id = vn.optional_id(alert_packet_id, "alert_packet_id")
    unknown = sorted(set(parameters) - set(PARAMETER_FIELDS))
    if unknown:
        raise refuse("unknown_parameter_field", f"unknown parameter fields: {', '.join(unknown)}")
    values = coded_values(
        code,
        status=vt.require_choice(status, vm.EVENT_STATUSES, "status"),
        target_code=target_code,
        transient_code=transient_code,
        alert_packet_id=alert_packet_id,
        notes=vt.optional_text(notes, "notes"),
        **resolve_sky_position(position),
        **_parameter_values(parameters, required=True),
    )
    with store.transaction():
        if target_code is not None:
            store.fetch("targets", target_code, "target")
        if alert_packet_id is not None:
            packet = fetch_by_id(store, "alert_packets", alert_packet_id, "alert_packet")
            packet_transient = packet["transient_code"]
            if packet_transient is not None and transient_code not in (None, packet_transient):
                raise conflict(
                    "alert_packet_transient_mismatch",
                    f"alert packet {alert_packet_id} promoted to {packet_transient}, "
                    f"not {transient_code}",
                )
            values["transient_code"] = packet_transient or transient_code
        if values["transient_code"] is not None:
            store.fetch("transient_events", str(values["transient_code"]), "transient_event")
        return _insert(
            store,
            values,
            actor,
            status=values["status"],
            target_code=target_code,
            transient_code=values["transient_code"],
        )


def update_event(
    store: Store,
    *,
    actor: str,
    code: str,
    position: SkyPosition | None = None,
    target_code: str | None = None,
    clear_target: bool = False,
    transient_code: str | None = None,
    clear_transient: bool = False,
    notes: str | None = None,
    **parameters: object,
) -> Row:
    """Correct parameters, position, or links; status moves separately."""
    actor, code = vt.require_actor_code(actor, code)
    unknown = sorted(set(parameters) - set(PARAMETER_FIELDS))
    if unknown:
        raise refuse("unknown_parameter_field", f"unknown parameter fields: {', '.join(unknown)}")
    changes: dict[str, object] = _parameter_values(parameters, required=False)
    if position is not None:
        changes.update(resolve_sky_position(position))
    for field, value, clear in (
        ("target_code", target_code, clear_target),
        ("transient_code", transient_code, clear_transient),
    ):
        if value is not None and clear:
            raise refuse("ambiguous_quantity", f"give either {field} or its clear flag, not both")
        if clear:
            changes[field] = None
        elif value is not None:
            changes[field] = vt.require_code(value, field)
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("microlensing_events", code, "microlensing_event")
        if changes.get("target_code") is not None:
            store.fetch("targets", str(changes["target_code"]), "target")
        if changes.get("transient_code") is not None:
            store.fetch("transient_events", str(changes["transient_code"]), "transient_event")
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "microlensing_event.update",
            {"fields": sorted(changes)},
            table="microlensing_events",
            label="microlensing_event",
        )
        return enrich_event(row)
