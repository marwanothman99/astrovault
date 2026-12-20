"""Counterpart candidates: vetting inputs and the derived score.

One row is one candidate electromagnetic counterpart to one
gravitational-wave event, linked to a catalogue target and/or a
transient event. At least one link is required: a candidate that
names neither a target nor a transient is a rumour, not a record.
Both links may stand together when a transient was discovered at
a catalogue target, and the pair is the strongest statement the
registry can make about identity.

The vetting checklist and score derive at read time from the
declared inputs and the event -- coincident time from the two
detection instants, host-distance consistency from the host
distance, tolerance, and event distance uncertainty, fading from
the stated rate -- through ``gw_vetting``, whose tiers are the
documented contract. Nothing about the score is stored, so
correcting a host distance or the event distance re-scores every
candidate honestly, and a candidate confirmed under old inputs
shows its new score beside its confirmed status for a human to
judge.

Confirmation is refused for a retracted event: the candidate
history stands, but confirming a counterpart to a withdrawn alert
would publish a claim the alert no longer supports. New
candidates for a retracted event are refused for the same reason
tiles are.

Why the host galaxy is text
---------------------------
Host identification arrives as a catalogue name from a galaxy
catalogue this registry does not hold. Stating it as text with an
optional distance keeps the claim visible without inventing a
galaxy registry; when the host is also a catalogue target, the
target link says so exactly.

Offset is stated, not derived
-----------------------------
The offset from the localisation is declared by whoever vetted
the candidate, because the localisation is a probability cloud,
not a point: offset from the highest-probability tile, from the
cloud centroid, and from the nearest tile edge are different
numbers, and the registry records the one the vetter used rather
than recomputing a different definition behind their back.
The confirmation workflow
-------------------------
A candidate is confirmed by a person, never by its score. The
score orders the vetting queue and states which evidence is
missing; confirmation is the judgement that the evidence, taken
together, identifies the counterpart. That separation is why a
candidate scoring nine hundred still sits at candidate status
until an operator moves it, and why a confirmed candidate whose
inputs are later corrected keeps its status beside its new,
lower score: the registry shows both the judgement and the
evidence as it now stands, and a human decides whether the
judgement survives. Rejection is likewise a judgement, and a
rejected candidate may return to candidate when a deeper image
or a revised host distance changes the picture.

Both links, and what each proves
--------------------------------
A target link says the candidate sits at a catalogue position
the network already knows, with a magnitude history and a host
that can be re-observed on any clear night. A transient link
says the candidate is itself a discovered transient, with a
light curve the transient registry follows. When both stand,
the transient was discovered at the catalogue target, and the
pair is the strongest identity statement available: the fading
measured on the transient and the host distance measured on the
target describe one object. The vetting inputs do not care
which link carries them, because coincident time, host
distance, fading, and offset are properties of the candidate's
claim, not of the catalogue that recorded it.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_gw as vg
from astrovault.errors import refuse, state
from astrovault.exact_quantities import (
    echo_scaled,
    optional_milli_quantity,
    reject_unknown_fields,
    scaled_quantity,
    stated,
)
from astrovault.gw_common import require_event_accepting
from astrovault.gw_vetting import vetting_components
from astrovault.registry_list import Page
from astrovault.registry_shapes import inserter, lister, status_setter
from astrovault.registry_write import add_notes_change, coded_values, field_updater, require_changes
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime

COUNTERPART_QUANTITY_FIELDS = (
    "offset_arcmin",
    "offset_arcmin_tenths",
    "magnitude",
    "magnitude_milli",
    "host_distance_mpc",
    "host_distance_mpc_milli",
    "fading_mag_per_day",
    "fading_milli_per_day",
)

_ECHOES = {
    "offset_arcmin_tenths": ("offset_arcmin", vn.format_tenths),
    "magnitude_milli": ("magnitude", vn.format_milli),
    "host_distance_mpc_milli": ("host_distance_mpc", vn.format_milli),
    "fading_milli_per_day": ("fading_mag_per_day", vn.format_milli),
}


def enrich_counterpart(row: Row, event: Row) -> Row:
    """Decimal echoes, checklist flags, and vetting score, in place."""
    echo_scaled(row, _ECHOES)
    detected = parse_datetime(str(row["detected_at"]), "detected_at")
    event_detected = parse_datetime(str(event["detected_at"]), "detected_at")
    delta_minutes = int((detected - event_detected).total_seconds()) // 60
    row.update(
        vetting_components(
            delta_minutes=delta_minutes,
            distance_mpc_milli=int(event["distance_mpc_milli"]),
            uncertainty_mpc_milli=int(event["distance_uncertainty_mpc_milli"]),
            host_distance_mpc_milli=row["host_distance_mpc_milli"],
            tolerance_bps=int(row["distance_tolerance_bps"]),
            fading_milli_per_day=row["fading_milli_per_day"],
            offset_arcmin_tenths=int(row["offset_arcmin_tenths"]),
        )
    )
    return row


def _quantities(quantities: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    if not partial or stated(quantities, "offset_arcmin", "offset_arcmin_tenths"):
        resolved["offset_arcmin_tenths"] = scaled_quantity(
            quantities,
            "offset_arcmin",
            "offset_arcmin_tenths",
            (vg.MIN_OFFSET_ARCMIN_TENTHS, vg.MAX_OFFSET_ARCMIN_TENTHS),
            vn.parse_decimal_tenths,
        )
    for column, text_name, bounds in (
        ("magnitude_milli", "magnitude", (vg.MIN_MAGNITUDE_MILLI, vg.MAX_MAGNITUDE_MILLI)),
        (
            "host_distance_mpc_milli",
            "host_distance_mpc",
            (vg.MIN_HOST_DISTANCE_MPC_MILLI, vg.MAX_HOST_DISTANCE_MPC_MILLI),
        ),
        (
            "fading_milli_per_day",
            "fading_mag_per_day",
            (vg.MIN_FADING_MILLI_PER_DAY, vg.MAX_FADING_MILLI_PER_DAY),
        ),
    ):
        if not partial or stated(quantities, text_name, column):
            resolved[column] = optional_milli_quantity(quantities, text_name, column, bounds)
    return resolved


_insert = inserter("counterpart_candidates", "counterpart_candidate")
_update = field_updater("counterpart_candidates", "counterpart_candidate")


def create_counterpart(
    store: Store,
    *,
    actor: str,
    code: str,
    gw_event_code: str,
    detected_at: str,
    target_code: str | None = None,
    transient_code: str | None = None,
    host_galaxy: str = "",
    distance_tolerance_bps: int = vg.DEFAULT_TOLERANCE_BPS,
    status: str = "candidate",
    notes: str = "",
    **quantities: Any,
) -> Row:
    """Declare one counterpart candidate, audited, with its score."""
    actor, code, gw_event_code = vt.require_actor_codes(
        actor, code=code, gw_event_code=gw_event_code
    )
    target_code, transient_code = vt.optional_codes(
        target_code=target_code, transient_code=transient_code
    )
    if target_code is None and transient_code is None:
        raise refuse(
            "counterpart_link_required",
            "a counterpart candidate must link a target and/or a transient event",
        )
    reject_unknown_fields(quantities, COUNTERPART_QUANTITY_FIELDS)
    values = coded_values(
        code,
        status=vt.require_choice(status, vg.COUNTERPART_STATUSES, "status"),
        gw_event_code=gw_event_code,
        target_code=target_code,
        transient_code=transient_code,
        detected_at=format_datetime(parse_datetime(detected_at, "detected_at")),
        host_galaxy=vt.optional_text(host_galaxy, "host_galaxy", max_length=200),
        distance_tolerance_bps=vn.require_int(
            distance_tolerance_bps,
            "distance_tolerance_bps",
            minimum=vg.MIN_TOLERANCE_BPS,
            maximum=vg.MAX_TOLERANCE_BPS,
        ),
        notes=vt.optional_text(notes, "notes"),
        **_quantities(quantities, partial=False),
    )
    with store.transaction():
        event = require_event_accepting(store, gw_event_code, "candidates")
        if target_code is not None:
            store.fetch("targets", target_code, "target")
        if transient_code is not None:
            store.fetch("transient_events", transient_code, "transient_event")
        row = _insert(
            store,
            values,
            actor,
            gw_event=gw_event_code,
            target=target_code,
            transient=transient_code,
        )
        return enrich_counterpart(row, event)


def get_counterpart(store: Store, code: str) -> Row:
    """One candidate with checklist and score derived from its event."""
    row = store.fetch("counterpart_candidates", vt.require_code(code), "counterpart_candidate")
    event = store.fetch("gw_events", str(row["gw_event_code"]), "gw_event")
    return enrich_counterpart(row, event)


def list_counterparts(
    store: Store, page: Page | None = None, **given: Any
) -> tuple[list[Row], int]:
    """Paged candidates, each scored against its own event."""
    lister_fn = lister(
        "counterpart_candidates",
        vg.COUNTERPART_STATUSES,
        ("code", "host_galaxy", "notes"),
        filters=(("gw_event_code", None), ("target_code", None), ("transient_code", None)),
        parent=("gw_event_code", "gw_events", "gw_event"),
    )
    rows, total = lister_fn(store, page, **given)
    events: dict[str, Row] = {}
    enriched: list[Row] = []
    for row in rows:
        event_code = str(row["gw_event_code"])
        if event_code not in events:
            events[event_code] = store.fetch("gw_events", event_code, "gw_event")
        enriched.append(enrich_counterpart(row, events[event_code]))
    return enriched, total


def _guard_confirmation(store: Store, row: Row, status: str) -> None:
    if status == "confirmed":
        event = store.fetch("gw_events", str(row["gw_event_code"]), "gw_event")
        if event["status"] == "retracted":
            raise state(
                "gw_event_retracted",
                f"gw event {row['gw_event_code']} is retracted; "
                "its candidates cannot be confirmed",
            )


_set_status = status_setter(
    "counterpart_candidates",
    "counterpart_candidate",
    vg.COUNTERPART_STATUSES,
    vg.COUNTERPART_TRANSITIONS,
    guard=_guard_confirmation,
)


def set_counterpart_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a candidate through its lifecycle, returned scored."""
    _set_status(store, actor=actor, code=code, status=status)
    return get_counterpart(store, code)


def update_counterpart(
    store: Store,
    *,
    actor: str,
    code: str,
    detected_at: str | None = None,
    host_galaxy: str | None = None,
    distance_tolerance_bps: int | None = None,
    notes: str | None = None,
    **quantities: Any,
) -> Row:
    """Correct vetting inputs; links and status never update here."""
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, COUNTERPART_QUANTITY_FIELDS)
    changes: dict[str, Any] = dict(_quantities(quantities, partial=True))
    if detected_at is not None:
        changes["detected_at"] = format_datetime(parse_datetime(detected_at, "detected_at"))
    if host_galaxy is not None:
        changes["host_galaxy"] = vt.optional_text(host_galaxy, "host_galaxy", max_length=200)
    if distance_tolerance_bps is not None:
        changes["distance_tolerance_bps"] = vn.require_int(
            distance_tolerance_bps,
            "distance_tolerance_bps",
            minimum=vg.MIN_TOLERANCE_BPS,
            maximum=vg.MAX_TOLERANCE_BPS,
        )
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("counterpart_candidates", code, "counterpart_candidate")
        _update(store, actor, code, changes)
    return get_counterpart(store, code)


def vetting_report(store: Store, code: str) -> dict[str, Any]:
    """The checklist and score breakdown for one candidate."""
    row = get_counterpart(store, code)
    return {
        "code": row["code"],
        "gw_event_code": row["gw_event_code"],
        "status": row["status"],
        "target_code": row["target_code"],
        "transient_code": row["transient_code"],
        "coincident_time": row["coincident_time"],
        "time_delta_minutes": row["time_delta_minutes"],
        "time_points": row["time_points"],
        "host_galaxy": row["host_galaxy"],
        "host_distance_consistent": row["host_distance_consistent"],
        "host_distance_diff_bps": row["host_distance_diff_bps"],
        "host_distance_allowance_bps": row["host_distance_allowance_bps"],
        "distance_points": row["distance_points"],
        "fading": row["fading"],
        "fading_points": row["fading_points"],
        "offset_arcmin_tenths": row["offset_arcmin_tenths"],
        "offset_points": row["offset_points"],
        "vetting_score": row["vetting_score"],
        "ok": row["status"] != "rejected" and int(row["vetting_score"]) >= 500,
    }
