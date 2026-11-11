"""Antennas: declared dishes with surveyed local positions.

One row is one dish at one site: diameter in milli-metres,
mount vocabulary, lifecycle status, and east/north/up position
in milli-metres in the common local frame its arrays survey in.
The position defaults to the frame origin, which is the honest
statement for a single-dish site or the array reference antenna;
an operator who has not surveyed a dish states the origin and
the baseline reports show exactly that, rather than a plausible
invented offset. Site is identity and does not update: a dish
that moves to another site is a new declaration with a new
survey, and the old row keeps the history of where it stood.
Diameter, mount, and position correct by update as surveys and
hardware change, audited with the changed field names.
Status is a claim about readiness, not existence. Operational
dishes join uv coverage; maintenance and offline dishes stay in
membership and in baseline geometry (the steel is still there)
but are excluded from coverage, with the exclusion counted in
the report so a thin uv plane is never a silent surprise.

Survey discipline
-----------------
A position correction is a new survey statement, not an edit
of history: the audit trail records that the east offset
changed and when, and baseline reports after the correction
use the new geometry while earlier reports remain reproducible
only from the audit trail and the stated values of their day.
That is deliberate. Storing position history as versioned rows
would let a coverage report ask for last month's geometry,
but it would also invite quietly rewriting the past when a
survey improves; the network's other registries chose audit
over versioning, and antennas follow them. Diameter and mount
correct the same way, because a re-surfaced dish or a replaced
mount is a hardware fact an operator states, not a derivation.
The one thing update refuses is the site: moving a dish
between sites changes which latitude a single-site array
rotates at and which site-scoped RFI events apply, so it is a
new declaration whose provenance is visible, never a field
edit that silently re-homes the hardware.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import validation_text as vt
from astrovault import vocab_radio as vr
from astrovault.exact_quantities import echo_milli, milli_quantity, reject_unknown_fields, stated
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store

_ECHOES = {
    "diameter_milli_m": "diameter_m",
    "east_milli_m": "east_m",
    "north_milli_m": "north_m",
    "up_milli_m": "up_m",
}


def enrich_antenna(row: Row) -> Row:
    """Decimal diameter and ENU spellings beside the exact integers."""
    return echo_milli(row, _ECHOES)


_insert = inserter("antennas", "antenna", enrich=enrich_antenna)
get_antenna, list_antennas, set_antenna_status = entity_shapes(
    "antennas",
    "antenna",
    vr.ANTENNA_STATUSES,
    vr.ANTENNA_TRANSITIONS,
    ("code", "name", "notes"),
    enrich=enrich_antenna,
    filters=(("site_code", None), ("mount", vr.ANTENNA_MOUNTS)),
)

QUANTITY_FIELDS = (
    "diameter_m",
    "diameter_milli_m",
    "east_m",
    "east_milli_m",
    "north_m",
    "north_milli_m",
    "up_m",
    "up_milli_m",
)

_POSITION_BOUNDS = {
    "east": (vr.MIN_POSITION_MILLI_M, vr.MAX_POSITION_MILLI_M),
    "north": (vr.MIN_POSITION_MILLI_M, vr.MAX_POSITION_MILLI_M),
    "up": (vr.MIN_POSITION_MILLI_M, vr.MAX_POSITION_MILLI_M),
}


def _quantity_values(inputs: Mapping[str, object], *, required: bool) -> dict[str, object]:
    """Diameter and ENU position from decimal-or-exact spellings.

    With ``required`` the diameter must be stated and unstated
    position axes fall back to the frame origin; without it only
    stated quantities appear, for updates.
    """
    values: dict[str, object] = {}
    if required or stated(inputs, "diameter_m", "diameter_milli_m"):
        values["diameter_milli_m"] = milli_quantity(
            inputs,
            "diameter_m",
            "diameter_milli_m",
            bounds=(vr.MIN_DIAMETER_MILLI_M, vr.MAX_DIAMETER_MILLI_M),
        )
    for axis, (minimum, maximum) in _POSITION_BOUNDS.items():
        if required or stated(inputs, f"{axis}_m", f"{axis}_milli_m"):
            values[f"{axis}_milli_m"] = milli_quantity(
                inputs,
                f"{axis}_m",
                f"{axis}_milli_m",
                bounds=(minimum, maximum),
                default=0 if required else None,
            )
    return values


def create_antenna(
    store: Store,
    *,
    actor: str,
    code: str,
    mount: str,
    name: str,
    site_code: str,
    status: str = "operational",
    notes: str = "",
    **quantities: object,
) -> Row:
    """Declare one dish at a site with its surveyed position, audited."""
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    values = coded_values(
        code,
        status=vt.require_choice(status, vr.ANTENNA_STATUSES, "status"),
        site_code=site_code,
        name=vt.require_text(name, "name"),
        mount=vt.require_choice(mount, vr.ANTENNA_MOUNTS, "mount"),
        notes=vt.optional_text(notes, "notes"),
        **_quantity_values(quantities, required=True),
    )
    with store.transaction():
        store.fetch("sites", site_code, "site")
        return _insert(store, values, actor, site_code=site_code, mount=values["mount"])


def update_antenna(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    mount: str | None = None,
    notes: str | None = None,
    **quantities: object,
) -> Row:
    """Correct name, mount, diameter, or surveyed position.

    The site is identity and never updates; status moves through
    its own lifecycle command.
    """
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    changes = _quantity_values(quantities, required=False)
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    if mount is not None:
        changes["mount"] = vt.require_choice(mount, vr.ANTENNA_MOUNTS, "mount")
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("antennas", code, "antenna")
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "antenna.update",
            {"fields": sorted(changes)},
            table="antennas",
            label="antenna",
        )
        return enrich_antenna(row)
