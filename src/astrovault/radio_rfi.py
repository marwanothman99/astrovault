"""RFI events and the observation overlap report.

A radio-frequency-interference event is one reported intrusion:
the site, the array, or both it was seen at, a minute-aligned
UTC window, a frequency range in milli-megahertz, a strength in
tenths of a decibel, a source from the declared vocabulary,
and an open/mitigated status. Mitigation is an audited act and
reopening is equally explicit, because interference that returns
after a fix is a new fact about the same event, not a new event
with the history amputated.

The overlap report flags radio observations whose window and
band both intersect an RFI event that applies to them. Time
overlap is half-open: an event ending exactly when an
observation starts does not flag it. Frequency overlap is
closed: bands touching at an edge share that edge frequency
and do flag, compared in exact doubled milli-megahertz so a
half-unit band edge is never rounded into or out of overlap.
An event applies when it names the observation's array, or
when it names a site where any member antenna of that array
stands; an event naming both applies on either ground, because
site-wide interference does not spare an array for being named
in a different report. Mitigated events do not flag unless the
caller asks to include them. The report exits partial while
any observation stands flagged, with every flagged pair named,
so a scheduler script can hold the block and an operator can
see exactly which event condemned it.

Why mitigated events stay on the record
--------------------------------------
Deleting a mitigated event would make the next occurrence
look like the first, and RFI work is pattern work: the
satellite pass that returns every evening at the same
frequency is recognised from its history, not from one
report. Status carries the operational meaning -- open flags,
mitigated does not -- while the row keeps the evidence.
Reopening rather than recording anew preserves the count of
times a mitigation failed, which is the number that justifies
hardware work over scheduling around the problem. Strength is
recorded in tenths of a decibel as reported, without a
reference level conversion, because the reporting receiver's
scale is the operator's declaration; the overlap report
deliberately ignores strength, since a weak event inside the
band still belongs in front of the operator who decides
whether it matters for this target.
"""

from __future__ import annotations

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_radio as vr
from astrovault.errors import refuse, state
from astrovault.radio_arrays import member_positions
from astrovault.radio_common import echo_milli, milli_quantity, reject_unknown_fields
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row, update_row
from astrovault.store import Row, Store

_ECHOES = {
    "frequency_min_milli_mhz": "frequency_min_mhz",
    "frequency_max_milli_mhz": "frequency_max_mhz",
}


def enrich_rfi(row: Row) -> Row:
    """Decimal frequency and strength spellings beside exact integers."""
    echo_milli(row, _ECHOES)
    row["strength_db"] = vn.format_tenths(int(row["strength_db_tenths"]))
    return row


list_rfi_events = child_lister(
    "rfi_events",
    "starts_at, id",
    (
        ("site_code", None),
        ("array_code", None),
        ("status", vr.RFI_STATUSES),
        ("source", vr.RFI_SOURCES),
    ),
    enrich=enrich_rfi,
)

QUANTITY_FIELDS = (
    "frequency_min_mhz",
    "frequency_min_milli_mhz",
    "frequency_max_mhz",
    "frequency_max_milli_mhz",
    "strength_db",
    "strength_db_tenths",
)


def get_rfi_event(store: Store, event_id: int) -> Row:
    """One RFI event by id, enriched."""
    event_id = vn.require_id(event_id, "id")
    return enrich_rfi(fetch_by_id(store, "rfi_events", event_id, "rfi_event"))


def record_rfi_event(
    store: Store,
    *,
    actor: str,
    starts_at: str,
    ends_at: str,
    site_code: str | None = None,
    array_code: str | None = None,
    source: str = "unknown",
    status: str = "open",
    notes: str = "",
    **quantities: object,
) -> Row:
    """Record one interference event against a site and/or array."""
    actor = vt.require_actor(actor)
    site_code, array_code = vt.optional_codes(site_code=site_code, array_code=array_code)
    if site_code is None and array_code is None:
        raise refuse("blank_field", "give site_code, array_code, or both")
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    starts, ends, _minutes = vd.parse_time_window(starts_at, ends_at, noun="RFI event")
    frequency_min = milli_quantity(
        quantities,
        "frequency_min_mhz",
        "frequency_min_milli_mhz",
        bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
    )
    frequency_max = milli_quantity(
        quantities,
        "frequency_max_mhz",
        "frequency_max_milli_mhz",
        bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
    )
    if frequency_min > frequency_max:
        raise refuse(
            "invalid_frequency_range",
            f"frequency_min {vn.format_milli(frequency_min)} MHz is above "
            f"frequency_max {vn.format_milli(frequency_max)} MHz",
        )
    strength = milli_quantity(
        quantities,
        "strength_db",
        "strength_db_tenths",
        bounds=(vr.MIN_STRENGTH_DB_TENTHS, vr.MAX_STRENGTH_DB_TENTHS),
        parser=vn.parse_decimal_tenths,
    )
    values: dict[str, object] = {
        "site_code": site_code,
        "array_code": array_code,
        "starts_at": vd.format_datetime(starts),
        "ends_at": vd.format_datetime(ends),
        "frequency_min_milli_mhz": frequency_min,
        "frequency_max_milli_mhz": frequency_max,
        "strength_db_tenths": strength,
        "source": vt.require_choice(source, vr.RFI_SOURCES, "source"),
        "status": vt.require_choice(status, vr.RFI_STATUSES, "status"),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        if site_code is not None:
            store.fetch("sites", site_code, "site")
        if array_code is not None:
            store.fetch("antenna_arrays", array_code, "antenna_array")
        row = insert_audited_row(
            store,
            "rfi_events",
            values,
            actor,
            "rfi_event.record",
            site_code=site_code,
            array_code=array_code,
            source=values["source"],
        )
        return enrich_rfi(row)


def set_rfi_status(store: Store, *, actor: str, event_id: int, status: str) -> Row:
    """Mitigate or reopen one RFI event, audited."""
    actor, event_id = vn.require_actor_id(actor, event_id, "id")
    status = vt.require_choice(status, vr.RFI_STATUSES, "status")
    with store.transaction():
        current = fetch_by_id(store, "rfi_events", event_id, "rfi_event")
        if current["status"] == status:
            raise state("already_in_state", f"rfi_event is already {status}")
        if status not in vr.RFI_TRANSITIONS[str(current["status"])]:
            raise state(
                "invalid_transition",
                f"rfi_event cannot move from {current['status']} to {status}",
            )
        update_row(store, "rfi_events", event_id, status=status)
        store.audit_action(actor, "rfi_event.status", str(event_id), status=status)
        return enrich_rfi(fetch_by_id(store, "rfi_events", event_id, "rfi_event"))


def _overlaps(observation: Row, event: Row, member_sites: set[str]) -> bool:
    """Whether one event applies to and intersects one observation."""
    applies = (
        event["array_code"] is not None and event["array_code"] == observation["array_code"]
    ) or (event["site_code"] is not None and event["site_code"] in member_sites)
    if not applies:
        return False
    time_overlap = str(observation["starts_at"]) < str(event["ends_at"]) and str(
        event["starts_at"]
    ) < str(observation["ends_at"])
    if not time_overlap:
        return False
    frequency = int(observation["frequency_milli_mhz"])
    bandwidth = int(observation["bandwidth_milli_mhz"])
    band_low = 2 * frequency - bandwidth
    band_high = 2 * frequency + bandwidth
    return band_low <= 2 * int(event["frequency_max_milli_mhz"]) and (
        2 * int(event["frequency_min_milli_mhz"]) <= band_high
    )


def rfi_overlap_report(
    store: Store,
    *,
    observation_code: str | None = None,
    array_code: str | None = None,
    include_mitigated: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Flag observations overlapping RFI in time and frequency.

    Optionally scoped to one observation or one array. The
    payload names every flagged observation with its events;
    ``ok`` is false while any flag stands, so the CLI exits
    partial with the full report printed.
    """
    observation_code, array_code = vt.optional_codes(
        observation_code=observation_code, array_code=array_code
    )
    limit = vn.require_int(limit, "limit", minimum=1, maximum=500)
    offset = vn.require_int(offset, "offset", minimum=0, maximum=10**9)
    if observation_code is not None:
        observations = [store.fetch("radio_observations", observation_code, "radio_observation")]
    elif array_code is not None:
        store.fetch("antenna_arrays", array_code, "antenna_array")
        observations = store.query(
            "SELECT * FROM radio_observations WHERE array_code = ? " "ORDER BY starts_at, code",
            (array_code,),
        )
    else:
        observations = store.query("SELECT * FROM radio_observations ORDER BY starts_at, code")
    events = store.query(
        "SELECT * FROM rfi_events WHERE status = 'open' ORDER BY starts_at, id"
        if not include_mitigated
        else "SELECT * FROM rfi_events ORDER BY starts_at, id"
    )
    sites_by_array: dict[str, set[str]] = {}
    flagged: list[dict[str, object]] = []
    for observation in observations:
        array = str(observation["array_code"])
        if array not in sites_by_array:
            sites_by_array[array] = {item.site_code for item in member_positions(store, array)}
        hits = [
            enrich_rfi(dict(event))
            for event in events
            if _overlaps(observation, event, sites_by_array[array])
        ]
        if hits:
            flagged.append(
                {
                    "observation_code": observation["code"],
                    "array_code": array,
                    "target_code": observation["target_code"],
                    "starts_at": observation["starts_at"],
                    "ends_at": observation["ends_at"],
                    "frequency_milli_mhz": observation["frequency_milli_mhz"],
                    "rfi_event_ids": [hit["id"] for hit in hits],
                    "rfi_events": hits,
                }
            )
    page = flagged[offset : offset + limit]
    return {
        "ok": not flagged,
        "flagged_observations": len(flagged),
        "observations_checked": len(observations),
        "include_mitigated": include_mitigated,
        "rows": page,
        "total": len(flagged),
        "limit": limit,
        "offset": offset,
    }


def mitigate_rfi_event(store: Store, *, actor: str, event_id: int) -> Row:
    """Mark one RFI event mitigated, audited."""
    return set_rfi_status(store, actor=actor, event_id=event_id, status="mitigated")


def reopen_rfi_event(store: Store, *, actor: str, event_id: int) -> Row:
    """Reopen one mitigated RFI event, audited."""
    return set_rfi_status(store, actor=actor, event_id=event_id, status="open")
