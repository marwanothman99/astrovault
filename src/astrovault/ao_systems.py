"""AO systems: declared deformable-mirror correction on a telescope.

One row is one adaptive-optics system: the telescope whose beam it
corrects, an optional instrument it feeds, actuator count,
wavefront-sensor kind, and loop rate. The telescope is identity and
does not update -- an AO bench moved to another telescope is a new
declaration with its own performance history, because Strehl numbers
are only comparable within one optical train. The instrument link,
when stated, must name an instrument currently mounted on that
telescope: an AO system feeding a camera on another telescope is a
declaration error, not a configuration. Actuator count, sensor kind,
and loop rate correct by update as hardware changes, audited with
the changed field names; status moves through its own lifecycle,
recommissioning through maintenance.

The summary report gathers what an operator asks about one system:
where it sits, how it has performed over every recorded row, how
many sessions and budgets and guide stars it carries, and how many
laser propagation minutes its lasers have completed. Every figure
derives from the child tables at read time; nothing is stored twice.

Why the instrument link is checked against the mount
---------------------------------------------------
An AO system feeds one instrument through one optical train. If the
named instrument is mounted on another telescope, every performance
row recorded against the system would attribute correction quality
to a camera that never saw the corrected beam. Checking the mount at
declaration and at update time costs one fetch and prevents a class
of silently wrong history that no later report could detect, because
the rows themselves would look perfectly reasonable. An unmounted
instrument is refused for the same reason: the link claims a feed
relationship that does not currently exist, and the honest sequence
is mount first, declare second.

Summary figures derive, never accumulate
----------------------------------------
The summary counts sessions, budgets, lasers, and propagation
minutes from the child tables on every read. A stored counter would
be faster and wrong in exactly the cases that matter: a cancelled
session, a superseded budget, a propagation completed after a gate
refusal. Deriving keeps one source of truth per fact, at a cost of
a handful of indexed counts that no operator will ever notice. The
performance aggregate rides along for the same reason -- the summary
is the glanceable answer, and a glance that disagrees with the
session aggregates would send operators hunting for a discrepancy
that is really two definitions.

Actuator count and loop rate are declarations, not telemetry
-------------------------------------------------------------
The registry records what the system is, not what it is doing this
second. Actuator count changes when hardware changes; loop rate
changes when the controller configuration changes; both are stated
by an operator who can be asked about them later. Live telemetry
belongs in performance rows, where each value carries its instant.
Keeping declaration and measurement apart is what lets a performance
row from last season be interpreted against the configuration that
produced it, provided configuration changes are declared when they
happen -- a discipline the audit trail makes visible when skipped.

Status changes are guarded by the shared lifecycle
--------------------------------------------------
Operational to maintenance to operational is the working loop;
offline recommissions through maintenance, never directly to
operational, because a system returning from storage needs its
alignment verified before it is trusted on sky. The transition
table is shared with guide stars and hardware generally, so the
rule is learned once and holds everywhere it applies.

Loop rate is stated in whole hertz
----------------------------------
Controllers run at rates like 500 or 1000 Hz, and whole-hertz
integers state those exactly. A fractional rate would be a
configuration nobody sets, and admitting it would force every
consumer to handle a decimal for no operational gain.

The summary is one payload for the console glance
-------------------------------------------------
Site, aggregate, and child counts arrive together so a status
display needs one call and cannot assemble a picture from reads
taken at different moments. Consistency of the glance matters more
than saving the counts nobody asked for.

Instrument clearing is explicit
-------------------------------
Removing an AO system's instrument link requires stating the clear
flag, not omitting the instrument, because omission means "leave
unchanged" in every partial update. Stating both a new instrument
and the clear flag is refused as ambiguous.

Telescope identity never updates
--------------------------------
An AO system moved to another telescope is a new declaration, so
historical sessions keep pointing at the system as it was.

Actuator bounds refuse the extra zero
-------------------------------------
A vendor sheet transcribed with a stray zero is refused at
declaration, not discovered in a fitting projection.

Summary counts derive on every read
-----------------------------------
No stored counter can disagree with the child tables.

Declaration and measurement stay apart
--------------------------------------
Configuration is declared; performance is measured with its instant.

A second system on the same telescope, such as a ground-layer
system beside a multi-conjugate one, declares independently and
summarises independently; nothing in this module assumes one
system per telescope, and the summary derivation is scoped by
system code throughout.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.errors import refuse
from astrovault.instruments import require_mounted_instrument
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store

_insert = inserter("ao_systems", "ao_system")
get_ao_system, list_ao_systems, set_ao_system_status = entity_shapes(
    "ao_systems",
    "ao_system",
    va.AO_STATUSES,
    va.AO_TRANSITIONS,
    ("code", "name", "notes"),
    filters=(
        ("telescope_code", None),
        ("instrument_code", None),
        ("wfs_kind", va.WFS_KINDS),
    ),
)


def _actuators(value: int | None) -> int:
    return vn.require_int(value, "actuators", minimum=va.MIN_ACTUATORS, maximum=va.MAX_ACTUATORS)


def _loop_rate(value: int | None) -> int:
    return vn.require_int(
        value, "loop_rate_hz", minimum=va.MIN_LOOP_RATE_HZ, maximum=va.MAX_LOOP_RATE_HZ
    )


def create_ao_system(
    store: Store,
    *,
    actor: str,
    code: str,
    telescope_code: str,
    name: str,
    actuators: int,
    wfs_kind: str,
    loop_rate_hz: int,
    instrument_code: str | None = None,
    status: str = "operational",
    notes: str = "",
) -> Row:
    """Declare one AO system on a telescope, audited."""
    actor, code = vt.require_actor_code(actor, code)
    telescope_code = vt.require_code(telescope_code, "telescope_code")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    values = coded_values(
        code,
        status=vt.require_choice(status, va.AO_STATUSES, "status"),
        telescope_code=telescope_code,
        instrument_code=instrument_code,
        name=vt.require_text(name, "name"),
        actuators=_actuators(actuators),
        wfs_kind=vt.require_choice(wfs_kind, va.WFS_KINDS, "wfs_kind"),
        loop_rate_hz=_loop_rate(loop_rate_hz),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        store.fetch("telescopes", telescope_code, "telescope")
        if instrument_code is not None:
            require_mounted_instrument(store, telescope_code, instrument_code)
        return _insert(
            store, values, actor, telescope_code=telescope_code, wfs_kind=values["wfs_kind"]
        )


def update_ao_system(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    actuators: int | None = None,
    wfs_kind: str | None = None,
    loop_rate_hz: int | None = None,
    instrument_code: str | None = None,
    clear_instrument: bool = False,
    notes: str | None = None,
) -> Row:
    """Correct name, hardware figures, or the instrument link.

    The telescope is identity and never updates; status moves
    through its own lifecycle command. Clearing the instrument link
    and stating a new one in the same update is ambiguous and
    refused by the shared quantity discipline's spirit: one
    statement, one meaning.
    """
    actor, code = vt.require_actor_code(actor, code)
    if clear_instrument and instrument_code is not None:
        raise refuse("ambiguous_quantity", "give only one of instrument_code or clear_instrument")
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    if actuators is not None:
        changes["actuators"] = _actuators(actuators)
    if wfs_kind is not None:
        changes["wfs_kind"] = vt.require_choice(wfs_kind, va.WFS_KINDS, "wfs_kind")
    if loop_rate_hz is not None:
        changes["loop_rate_hz"] = _loop_rate(loop_rate_hz)
    if instrument_code is not None:
        changes["instrument_code"] = vt.require_code(instrument_code, "instrument_code")
    if clear_instrument:
        changes["instrument_code"] = None
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        system = store.fetch("ao_systems", code, "ao_system")
        if instrument_code is not None:
            require_mounted_instrument(
                store, str(system["telescope_code"]), str(changes["instrument_code"])
            )
        return apply_update(
            store,
            actor,
            code,
            changes,
            "ao_system.update",
            {"fields": sorted(changes)},
            table="ao_systems",
            label="ao_system",
        )


def ao_system_summary(store: Store, code: str) -> dict[str, object]:
    """One system's site, performance aggregate, and child counts."""
    from astrovault.ao_performance import performance_aggregate

    system = get_ao_system(store, code)
    telescope = store.fetch("telescopes", str(system["telescope_code"]), "telescope")
    counts = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM ao_sessions WHERE ao_system_code = ?) AS sessions, "
        "(SELECT COUNT(*) FROM ao_sessions WHERE ao_system_code = ? AND status = 'open') "
        "AS open_sessions, "
        "(SELECT COUNT(*) FROM ao_error_budgets WHERE ao_system_code = ? "
        "AND status = 'active') AS active_budgets, "
        "(SELECT COUNT(*) FROM guide_stars WHERE ao_system_code = ?) AS laser_guide_stars, "
        "(SELECT COALESCE(SUM(p.minutes), 0) FROM laser_propagations p "
        "JOIN guide_stars g ON g.code = p.guide_star_code "
        "WHERE g.ao_system_code = ? AND p.status = 'completed') AS propagation_minutes",
        (code, code, code, code, code),
    )
    assert counts is not None  # noqa: S101 - aggregate always returns one row
    return {
        "ao_system": system,
        "site_code": telescope["site_code"],
        "performance": performance_aggregate(store, code),
        **{key: int(value) for key, value in counts.items()},
    }
