"""Guide stars: natural catalogue stars and laser guide stars.

One registry, two kinds, because an AO session asks the same
question of both -- what is the loop closing on -- while their
declarations differ completely. A natural guide star links a
catalogue target and states its magnitude in milli-magnitudes; one
declaration per target, since a second magnitude for the same star
without a band to distinguish it is a contradiction, not a choice.
A laser guide star links the AO system whose laser creates it and
states power in tenths of a watt and wavelength in nanometres,
defaulting to the sodium line at 589 nm when unstated; several
lasers may serve one system, as multi-laser asterisms do.

Stating the other kind's fields is refused, not ignored: a natural
star with a laser power, or a laser with a magnitude, is a
declaration the operator did not mean, and silently dropping half
of it would store a different statement than the one made. The
schema repeats the shape as a CHECK constraint. Kind and links are
identity and do not update; magnitude, power, wavelength, name, and
notes correct by update, because a re-measured magnitude and a
replaced laser head are hardware facts. Status is the shared
operational / maintenance / offline lifecycle: for a natural star,
maintenance suspends it pending re-measurement and offline withdraws
it from the usable catalogue.

A laser guide star's row also derives its shutter state from the
shutter event log and its completed propagation minutes from the
propagation log, at read time. Those figures are safety history;
deriving them means the guide-star record can never claim a shutter
state or a propagation total the logs do not support. Natural stars
report null for both -- a star has no shutter, and saying so is
more honest than a zero that looks like a measurement.

One registry, two kinds, and why not two tables
----------------------------------------------
Natural and laser guide stars could have been separate tables, and
the kind-shape constraint would have vanished. They share one
registry because operations treats them as one question -- what is
the wavefront reference tonight -- and because sessions point at
either kind through one foreign key. Two tables would force every
session, report, and metric to union two sources and would let a
natural and a laser star share a code, which is exactly the ambiguity
a night log cannot afford when somebody writes "guide star closed"
meaning the shutter. The constraint cost is paid once, in the schema,
and the kind-field refusals in this module translate it into errors
an operator can act on.

Magnitude for one kind, power for the other
-------------------------------------------
A natural star's brightness is a property of the sky; a laser star's
brightness is a property of the projector, stated as power and
wavelength because those are what the safety case and the return-flux
estimate consume. Storing a pseudo-magnitude for a laser star would
invite comparisons the physics does not support, since return flux
depends on sodium column density and range gating as much as on
launched power. The registry therefore records what each kind
actually is, and reports that want a common brightness axis must say
what model they used to build it.

Shutter state is derived from events
------------------------------------
The current shutter position is the latest event, never a column.
A column could disagree with the event history after a crash between
the two writes, and in a disagreement the safety gate would have to
guess which record describes the beam. Deriving from events makes
the history the only truth: the gate, the detail view, and an
auditor replaying the night all read the same rows. The cost is one
indexed lookup per laser, paid gladly.

Updates cannot change kind, and why that matters
------------------------------------------------
A guide star's kind is its identity: sessions, shutter events, and
propagation history all interpret the row through it. Allowing a
natural star to become a laser star by update would rewrite the
meaning of every historical reference in one statement. The honest
sequence is to retire the old declaration and create the new one,
leaving both rows for the auditor. The same rule keeps the target
and system links fixed; a laser moved to another AO system is a new
declaration, because its safety case was approved against the old
system's interlocks.

One natural star per target, for now
------------------------------------
A target may in principle be guided on by different natural stars
in different instrument rotations, but the registry keeps one
declaration per target so "the guide star for this target" is never
ambiguous in a night log. A second declaration is refused as a
conflict naming the existing star, forcing the operator to update
or retire the first. If multi-star asterisms arrive, they will
arrive as their own declaration kind rather than by quietly
relaxing this index.

Detail view joins what the operator asks together
-------------------------------------------------
Showing a laser guide star answers the three questions asked at
the console -- is the shutter open, how long has it propagated,
how many sessions -- in one payload, derived from the event and
propagation tables at read time. A natural star reports those
fields as null rather than omitting them, so consumers handle one
shape and the absence is explicit rather than a missing key to
guess about.

Magnitude updates track the catalogue, not the night
----------------------------------------------------
A natural star's magnitude is corrected when the catalogue value
is revised, not nightly; nightly brightness variation belongs in
performance rows as guide-star magnitude at measurement time. The
registry value is the declared reference, the row value is the
observed context, and keeping both prevents a catalogue correction
from rewriting history.

Laser power is tenths of a watt
-------------------------------
Projectors are specified like 22.5 W, and tenths state that
exactly in an integer. Whole watts would round a real distinction
away; hundredths would pretend a precision the power meter does
not have. The unit matches how the hardware is actually specified
and measured.

Retiring a star is a status, not a deletion
-------------------------------------------
Sessions and propagations reference guide stars historically, so
retirement is the offline status. The row remains for every report
that names it, and recommissioning passes through maintenance like
every other lifecycle in the registry.

Notes are free text on every declaration
---------------------------------------
Guide-star notes carry the operational context -- a nearby bright
star, a sodium-layer quirk -- that no vocabulary anticipates, and
search covers them so the context is findable later.

Wavelength updates track hardware swaps
---------------------------------------
A projector replaced at another wavelength updates the declaration;
history keeps the sessions it served.

Natural magnitude bounds span the usable sky
--------------------------------------------
From Sirius to the faintest centroidable star, and no further.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.errors import conflict, refuse
from astrovault.exact_quantities import (
    echo_scaled,
    milli_quantity,
    optional_milli_quantity,
    reject_unknown_fields,
    scaled_quantity,
    stated,
)
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store

_ECHOES = {
    "magnitude_milli": ("magnitude", vn.format_milli),
    "laser_power_tenths_w": ("laser_power_w", vn.format_tenths),
}

QUANTITY_FIELDS = (
    "magnitude",
    "magnitude_milli",
    "power_w",
    "power_tenths_w",
)


def enrich_guide_star(row: Row) -> Row:
    """Decimal magnitude/power echoes beside the exact integers."""
    return echo_scaled(row, _ECHOES)


_insert = inserter("guide_stars", "guide_star", enrich=enrich_guide_star)
get_guide_star, list_guide_stars, set_guide_star_status = entity_shapes(
    "guide_stars",
    "guide_star",
    va.GUIDE_STAR_STATUSES,
    va.GUIDE_STAR_TRANSITIONS,
    ("code", "name", "notes"),
    enrich=enrich_guide_star,
    filters=(
        ("kind", va.GUIDE_STAR_KINDS),
        ("target_code", None),
        ("ao_system_code", None),
    ),
)


def _natural_values(quantities: dict[str, object], target_code: str | None) -> dict[str, object]:
    if stated(quantities, "power_w", "power_tenths_w"):
        raise refuse("guide_star_kind_fields", "a natural guide star states no laser power")
    if target_code is None:
        raise refuse("blank_field", "target_code is required for a natural guide star")
    return {
        "target_code": vt.require_code(target_code, "target_code"),
        "ao_system_code": None,
        "magnitude_milli": milli_quantity(
            quantities,
            "magnitude",
            "magnitude_milli",
            (va.MIN_MAGNITUDE_MILLI, va.MAX_MAGNITUDE_MILLI),
        ),
        "laser_power_tenths_w": None,
        "wavelength_nm": None,
    }


def _laser_values(
    quantities: dict[str, object],
    ao_system_code: str | None,
    wavelength_nm: int | None,
) -> dict[str, object]:
    if stated(quantities, "magnitude", "magnitude_milli"):
        raise refuse("guide_star_kind_fields", "a laser guide star states no magnitude")
    if ao_system_code is None:
        raise refuse("blank_field", "ao_system_code is required for a laser guide star")
    return {
        "target_code": None,
        "ao_system_code": vt.require_code(ao_system_code, "ao_system_code"),
        "magnitude_milli": None,
        "laser_power_tenths_w": scaled_quantity(
            quantities,
            "power_w",
            "power_tenths_w",
            (va.MIN_LASER_POWER_TENTHS_W, va.MAX_LASER_POWER_TENTHS_W),
            vn.parse_decimal_tenths,
        ),
        "wavelength_nm": vn.require_int(
            va.DEFAULT_LASER_WAVELENGTH_NM if wavelength_nm is None else wavelength_nm,
            "wavelength_nm",
            minimum=va.MIN_LASER_WAVELENGTH_NM,
            maximum=va.MAX_LASER_WAVELENGTH_NM,
        ),
    }


def create_guide_star(
    store: Store,
    *,
    actor: str,
    code: str,
    kind: str,
    name: str,
    target_code: str | None = None,
    ao_system_code: str | None = None,
    wavelength_nm: int | None = None,
    status: str = "operational",
    notes: str = "",
    **quantities: object,
) -> Row:
    """Declare one natural or laser guide star, audited."""
    actor, code = vt.require_actor_code(actor, code)
    kind = vt.require_choice(kind, va.GUIDE_STAR_KINDS, "kind")
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    if kind == "natural":
        if ao_system_code is not None or wavelength_nm is not None:
            raise refuse(
                "guide_star_kind_fields",
                "a natural guide star states no AO system or laser wavelength",
            )
        shape = _natural_values(quantities, target_code)
    else:
        if target_code is not None:
            raise refuse("guide_star_kind_fields", "a laser guide star states no target")
        shape = _laser_values(quantities, ao_system_code, wavelength_nm)
    values = coded_values(
        code,
        status=vt.require_choice(status, va.GUIDE_STAR_STATUSES, "status"),
        kind=kind,
        name=vt.require_text(name, "name"),
        notes=vt.optional_text(notes, "notes"),
        **shape,
    )
    with store.transaction():
        if kind == "natural":
            store.fetch("targets", str(shape["target_code"]), "target")
            duplicate = store.query_one(
                "SELECT code FROM guide_stars WHERE kind = 'natural' AND target_code = ?",
                (shape["target_code"],),
            )
            if duplicate is not None:
                raise conflict(
                    "guide_star_target_exists",
                    f"target {shape['target_code']} already has natural guide star "
                    f"{duplicate['code']}",
                )
        else:
            store.fetch("ao_systems", str(shape["ao_system_code"]), "ao_system")
        return _insert(store, values, actor, kind=kind)


def update_guide_star(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    wavelength_nm: int | None = None,
    notes: str | None = None,
    **quantities: object,
) -> Row:
    """Correct name, magnitude, laser power/wavelength, or notes.

    Kind and links are identity. A quantity belonging to the other
    kind is refused with the same code creation uses.
    """
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    with store.transaction():
        star = store.fetch("guide_stars", code, "guide_star")
        changes: dict[str, object] = {}
        if name is not None:
            changes["name"] = vt.require_text(name, "name")
        if star["kind"] == "natural":
            if stated(quantities, "power_w", "power_tenths_w") or wavelength_nm is not None:
                raise refuse(
                    "guide_star_kind_fields", "a natural guide star states no laser fields"
                )
            magnitude = optional_milli_quantity(
                quantities,
                "magnitude",
                "magnitude_milli",
                (va.MIN_MAGNITUDE_MILLI, va.MAX_MAGNITUDE_MILLI),
            )
            if magnitude is not None:
                changes["magnitude_milli"] = magnitude
        else:
            if stated(quantities, "magnitude", "magnitude_milli"):
                raise refuse("guide_star_kind_fields", "a laser guide star states no magnitude")
            if stated(quantities, "power_w", "power_tenths_w"):
                changes["laser_power_tenths_w"] = scaled_quantity(
                    quantities,
                    "power_w",
                    "power_tenths_w",
                    (va.MIN_LASER_POWER_TENTHS_W, va.MAX_LASER_POWER_TENTHS_W),
                    vn.parse_decimal_tenths,
                )
            if wavelength_nm is not None:
                changes["wavelength_nm"] = vn.require_int(
                    wavelength_nm,
                    "wavelength_nm",
                    minimum=va.MIN_LASER_WAVELENGTH_NM,
                    maximum=va.MAX_LASER_WAVELENGTH_NM,
                )
        add_notes_change(changes, notes)
        require_changes(changes)
        detail = {"fields": sorted(changes), "kind": star["kind"]}
        updated = apply_update(
            store,
            actor,
            code,
            changes,
            "guide_star.update",
            detail,
            table="guide_stars",
            label="guide_star",
        )
        return enrich_guide_star(updated)


def guide_star_detail(store: Store, code: str) -> Row:
    """One guide star with derived shutter state and propagation log.

    Laser stars derive ``shutter_state`` (``open``/``closed`` from
    the latest shutter event, ``closed`` before any event -- a laser
    that has never been opened is shut) and completed propagation
    minutes/sessions. Natural stars report null for all three.
    """
    row = get_guide_star(store, code)
    if row["kind"] != "laser":
        row["shutter_state"] = None
        row["propagation_minutes"] = None
        row["propagation_sessions"] = None
        return row
    latest = store.query_one(
        "SELECT event FROM laser_shutters WHERE guide_star_code = ? "
        "ORDER BY occurred_at DESC, id DESC LIMIT 1",
        (code,),
    )
    totals = store.query_one(
        "SELECT COALESCE(SUM(minutes), 0) AS minutes, COUNT(*) AS sessions "
        "FROM laser_propagations WHERE guide_star_code = ? AND status = 'completed'",
        (code,),
    )
    assert totals is not None  # noqa: S101 - aggregate always returns one row
    row["shutter_state"] = (
        "open" if latest is not None and latest["event"] == "opened" else "closed"
    )
    row["propagation_minutes"] = int(totals["minutes"])
    row["propagation_sessions"] = int(totals["sessions"])
    return row
