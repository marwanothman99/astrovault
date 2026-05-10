"""Occultation events and station reports.

An event is one predicted stellar occultation: minor
planet, star target, predicted instant (exact seconds),
shadow width and velocity, probability in basis points.
Predictions arrive from external computation; the
approximate ephemeris in ``minor_planet_orbits`` does not
derive shadow paths. Prediction corrections are allowed
only while ``predicted``; afterwards only notes change.

A report is one station's outcome. Positive reports state
disappearance/reappearance to exact seconds; duration and
chord are derived exactly (chord milli-km = duration
seconds x shadow velocity milli-km/s). A chord exceeding
the shadow width by more than a tenth is refused.
Negative reports carry no times or chord. A positive
report moves a predicted event to ``observed`` in the same
transaction; ``missed`` is never inferred from negatives.
Cancelled events accept no reports; one report per
observer per site per event; corrections are notes-only.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_minor_planets as vm
from astrovault.errors import conflict, refuse, state
from astrovault.registry_list import Page, paged_table
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import (
    add_notes_change,
    apply_notes_update,
    apply_update,
    coded_values,
    fetch_by_id,
    insert_audited_row,
    require_changes,
    update_row,
)
from astrovault.store import Row, Store


def enrich_event(row: Row) -> Row:
    """Decimal spellings beside the stored exact integers."""
    row["shadow_velocity_km_s"] = vn.format_milli(int(row["shadow_velocity_milli_km_s"]))
    row["probability_percent"] = vn.format_milli(int(row["probability_bps"]) * 10)
    return row


_insert = inserter("occultation_events", "occultation", enrich=enrich_event)
get_occultation_event, _list_events, set_occultation_status = entity_shapes(
    "occultation_events",
    "occultation",
    vm.OCCULTATION_STATUSES,
    vm.OCCULTATION_TRANSITIONS,
    ("code",),
    enrich=enrich_event,
    filters=(("minor_planet_code", None), ("target_code", None)),
)


def list_occultation_events(
    store: Store,
    page: Page | None = None,
    *,
    minor_planet_code: str | None = None,
    target_code: str | None = None,
) -> tuple[list[Row], int]:
    """Paged events; named planet/star filters must exist."""
    if minor_planet_code is not None:
        store.fetch(
            "minor_planets", vt.require_code(minor_planet_code, "minor_planet_code"), "minor_planet"
        )
    if target_code is not None:
        store.fetch("targets", vt.require_code(target_code, "target_code"), "target")
    return _list_events(store, page, minor_planet_code=minor_planet_code, target_code=target_code)


def _exact_instant(value: str | None, field: str) -> datetime:
    """One UTC instant to exact seconds; sub-second is refused."""
    moment = vd.parse_datetime(value, field)
    if moment.microsecond:
        raise refuse(
            "datetime_not_second_aligned",
            f"{field} must be aligned to a whole second: {value!r}",
        )
    return moment


def _probability_bps(probability: str | int | None, probability_bps: int | None) -> int:
    """Probability as percent text or exact basis points."""

    def percent_to_bps(value: str | int | None, field: str) -> int:
        milli_percent = vn.parse_decimal_milli(value, field)
        if milli_percent % 10:
            raise refuse(
                "fractional_bps", f"{field} is not a whole number of basis points: {value!r}"
            )
        return milli_percent // 10

    return vn.parse_exact_bounded(
        probability,
        probability_bps,
        percent_to_bps,
        "probability",
        minimum=vm.MIN_PROBABILITY_BPS,
        maximum=vm.MAX_PROBABILITY_BPS,
    )


def _shadow_velocity(text: str | int | None, exact: int | None) -> int:
    return vn.parse_exact_bounded(
        text,
        exact,
        vn.parse_decimal_milli,
        "shadow_velocity",
        minimum=vm.MIN_SHADOW_VELOCITY_MILLI_KM_S,
        maximum=vm.MAX_SHADOW_VELOCITY_MILLI_KM_S,
    )


def create_occultation_event(
    store: Store,
    *,
    actor: str,
    code: str,
    minor_planet_code: str,
    target_code: str,
    predicted_at: str,
    shadow_width_km: int,
    shadow_velocity: str | int | None = None,
    shadow_velocity_milli_km_s: int | None = None,
    probability: str | int | None = None,
    probability_bps: int | None = None,
    notes: str = "",
) -> Row:
    """Record one predicted occultation, audited."""
    actor, code = vt.require_actor_code(actor, code)
    minor_planet_code, target_code = vt.require_codes(
        minor_planet_code=minor_planet_code, target_code=target_code
    )
    predicted = _exact_instant(predicted_at, "predicted_at")
    values = coded_values(
        code,
        status="predicted",
        minor_planet_code=minor_planet_code,
        target_code=target_code,
        predicted_at=vd.format_datetime(predicted),
        shadow_width_km=vn.require_int(
            shadow_width_km,
            "shadow_width_km",
            minimum=vm.MIN_SHADOW_WIDTH_KM,
            maximum=vm.MAX_SHADOW_WIDTH_KM,
        ),
        shadow_velocity_milli_km_s=_shadow_velocity(shadow_velocity, shadow_velocity_milli_km_s),
        probability_bps=_probability_bps(probability, probability_bps),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        store.fetch("minor_planets", minor_planet_code, "minor_planet")
        store.fetch("targets", target_code, "target")
        return _insert(
            store,
            values,
            actor,
            minor_planet_code=minor_planet_code,
            target_code=target_code,
            predicted_at=values["predicted_at"],
        )


def update_occultation_event(
    store: Store,
    *,
    actor: str,
    code: str,
    predicted_at: str | None = None,
    shadow_width_km: int | None = None,
    shadow_velocity: str | int | None = None,
    shadow_velocity_milli_km_s: int | None = None,
    probability: str | int | None = None,
    probability_bps: int | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a prediction while predicted; notes may always change."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if predicted_at is not None:
        changes["predicted_at"] = vd.format_datetime(_exact_instant(predicted_at, "predicted_at"))
    if shadow_width_km is not None:
        changes["shadow_width_km"] = vn.require_int(
            shadow_width_km,
            "shadow_width_km",
            minimum=vm.MIN_SHADOW_WIDTH_KM,
            maximum=vm.MAX_SHADOW_WIDTH_KM,
        )
    if shadow_velocity is not None or shadow_velocity_milli_km_s is not None:
        changes["shadow_velocity_milli_km_s"] = _shadow_velocity(
            shadow_velocity, shadow_velocity_milli_km_s
        )
    if probability is not None or probability_bps is not None:
        changes["probability_bps"] = _probability_bps(probability, probability_bps)
    prediction_changes = sorted(changes)
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        event = store.fetch("occultation_events", code, "occultation")
        if prediction_changes and event["status"] != "predicted":
            raise state(
                "event_not_predicted",
                f"occultation {code} is {event['status']}; its prediction is history",
            )
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "occultation.update",
            {"fields": sorted(changes)},
            table="occultation_events",
            label="occultation",
        )
        return enrich_event(row)


def enrich_report(row: Row) -> Row:
    """Chord decimal spelling beside the stored milli-kilometres."""
    chord = row.get("chord_length_milli_km")
    row["chord_length_km"] = vn.format_milli(int(chord)) if chord is not None else None
    return row


def record_occultation_report(
    store: Store,
    *,
    actor: str,
    event_code: str,
    site_code: str,
    observer: str,
    outcome: str,
    cross_track_offset_km: int,
    station: str = "",
    disappearance_at: str | None = None,
    reappearance_at: str | None = None,
    notes: str = "",
) -> Row:
    """Record one station's outcome; a positive observes the event."""
    actor = vt.require_actor(actor)
    event_code, site_code = vt.require_codes(event_code=event_code, site_code=site_code)
    observer = vt.require_text(observer, "observer", max_length=200)
    outcome = vt.require_choice(outcome, vm.REPORT_OUTCOMES, "outcome")
    offset = vn.require_int(
        cross_track_offset_km,
        "cross_track_offset_km",
        minimum=vm.MIN_CROSS_TRACK_OFFSET_KM,
        maximum=vm.MAX_CROSS_TRACK_OFFSET_KM,
    )
    disappearance = reappearance = None
    duration: int | None = None
    if outcome == "positive":
        if disappearance_at is None or reappearance_at is None:
            raise refuse(
                "report_times_required",
                "a positive report states disappearance_at and reappearance_at",
            )
        disappearance = _exact_instant(disappearance_at, "disappearance_at")
        reappearance = _exact_instant(reappearance_at, "reappearance_at")
        duration = int((reappearance - disappearance).total_seconds())
        if duration <= 0:
            raise refuse(
                "invalid_report_window",
                "reappearance_at must be after disappearance_at",
            )
        if duration > vm.MAX_REPORT_DURATION_SECONDS:
            raise refuse(
                "report_duration_too_long",
                f"an occultation chord lasts at most "
                f"{vm.MAX_REPORT_DURATION_SECONDS} seconds: {duration}",
            )
    elif disappearance_at is not None or reappearance_at is not None:
        raise refuse(
            "negative_report_times",
            "a negative report carries no disappearance/reappearance times",
        )
    with store.transaction():
        event = store.fetch("occultation_events", event_code, "occultation")
        store.fetch("sites", site_code, "site")
        if event["status"] == "cancelled":
            raise state("event_cancelled", f"occultation {event_code} is cancelled")
        duplicate = store.query_one(
            "SELECT id FROM occultation_reports "
            "WHERE event_code = ? AND site_code = ? AND observer = ?",
            (event_code, site_code, observer),
        )
        if duplicate is not None:
            raise conflict(
                "occultation_report_exists",
                f"{observer} already reported {event_code} from {site_code} "
                f"(id {duplicate['id']})",
            )
        chord_milli: int | None = None
        if duration is not None:
            chord_milli = duration * int(event["shadow_velocity_milli_km_s"])
            width_milli = int(event["shadow_width_km"]) * 1000
            allowed = width_milli + width_milli * vm.CHORD_WIDTH_TOLERANCE_BPS // 10_000
            if chord_milli > allowed:
                raise refuse(
                    "chord_exceeds_shadow",
                    f"chord {vn.format_milli(chord_milli)} km exceeds shadow width "
                    f"{event['shadow_width_km']} km by more than a tenth",
                )
        row = insert_audited_row(
            store,
            "occultation_reports",
            {
                "event_code": event_code,
                "site_code": site_code,
                "station": vt.optional_text(station, "station", max_length=200),
                "observer": observer,
                "outcome": outcome,
                "disappearance_at": (
                    vd.format_datetime(disappearance) if disappearance is not None else None
                ),
                "reappearance_at": (
                    vd.format_datetime(reappearance) if reappearance is not None else None
                ),
                "duration_seconds": duration,
                "chord_length_milli_km": chord_milli,
                "cross_track_offset_km": offset,
                "notes": vt.optional_text(notes, "notes"),
            },
            actor,
            "occultation_report.record",
            event_code=event_code,
            site_code=site_code,
            outcome=outcome,
        )
        if outcome == "positive" and event["status"] == "predicted":
            update_row(store, "occultation_events", event_code, {"status": "observed"})
            store.audit_action(
                actor,
                "occultation.status",
                event_code,
                **{"from": "predicted"},
                to="observed",
                report_id=row["id"],
            )
        return enrich_report(row)


def get_occultation_report(store: Store, report_id: int) -> Row:
    """One report by id."""
    row = fetch_by_id(
        store, "occultation_reports", vn.require_id(report_id, "id"), "occultation_report"
    )
    return enrich_report(row)


def list_occultation_reports(
    store: Store,
    *,
    event_code: str,
    outcome: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged reports for one event, recording order."""
    event_code = vt.require_code(event_code, "event_code")
    store.fetch("occultation_events", event_code, "occultation")
    rows, total = paged_table(
        store,
        "occultation_reports",
        equals={
            "event_code": event_code,
            "outcome": vt.optional_choice(outcome, vm.REPORT_OUTCOMES, "outcome"),
        },
        order_by="id",
        page=(limit, offset),
    )
    return [enrich_report(row) for row in rows], total


def update_occultation_report(
    store: Store, *, actor: str, report_id: int, notes: str | None = None
) -> Row:
    """Correct a report's notes; its timing is history."""
    actor = vt.require_actor(actor)
    return apply_notes_update(
        store,
        actor,
        vn.require_id(report_id, "id"),
        {},
        notes,
        table="occultation_reports",
        label="occultation_report",
        action="occultation_report.update",
        enrich=enrich_report,
    )
