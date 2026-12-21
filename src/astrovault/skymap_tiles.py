"""Sky-map tiles: the discrete form of a localisation.

One row is one tile of one event's sky map: a centre in exact
integer micro-arcseconds, a radius in tenths of a degree, and the
probability mass the tile claims in basis points. Active tiles for
one event may not claim more than 10000 basis points between
them; the sum is checked on creation, on correction, and on
reactivation, because each of those is a moment the active set
grows. A superseded tile claims nothing and may hold any stated
probability, which is what lets a revised sky map be declared
beside the old one before the old tiles are stood down.

Two active tiles for one event may not share a centre: identical
centres with different radii are one region described twice, and
the coverage arithmetic would count its probability twice. The
centre may correct by update, re-checked against the same rule.

Tiles for a retracted event are refused. The event's existing
tiles stand as history, but new sky-map work against a withdrawn
alert is exactly the wasted pointing the retraction exists to
prevent.

Why tiles are declared, not ingested
-----------------------------------
A real sky map is a HEALPix raster with millions of pixels; this
registry holds the tiling an operator or a tiling program chose to
state -- tens to hundreds of pointings with rounded probability
mass. Declaring tiles explicitly keeps the coverage arithmetic
exact and auditable: every basis point in a credible region traces
to a row somebody stated, and the residual unmapped probability
is visible instead of being absorbed by raster normalisation.

Superseded is not deleted
-------------------------
When a revised sky map arrives, old tiles supersede and new tiles
declare. Last night's coverage report named the old tiles; if
they vanished, the report could not be explained. Superseding
keeps the explanation and removes the claim.

Radius is a statement, not a measurement
---------------------------------------
The radius states the circle the probability mass is claimed
inside, as the tiling program stated it. Area and density derive
from it as flat-sky approximations named in the payload; they rank
tiles and size credible regions, and are never presented as
surveyed geometry.
Revised sky maps
----------------
A revised localisation arrives as new tiles, not as edits to the
old ones. The operator supersedes the tiles the revision
replaces, declares the new set against the same event, and the
coverage report from before the revision remains explainable:
the superseded tiles still carry the probability they claimed,
they simply claim nothing now. Superseding frees probability
room and centre uniqueness together, because both rules guard
the active set only; reactivating a tile re-checks both, since
the room it left may have been claimed by its replacement in
the meantime. That asymmetry is deliberate. Leaving the active
set is always safe, rejoining it is a new claim on a finite
budget and is judged like one.

What a tile is not
------------------
A tile is not a pointing, a field of view, or an observation.
It states probability mass inside a circle, nothing about
whether any telescope can see that circle tonight, how long a
visit should last, or whether the mass was already covered.
Those questions belong to the tiling planner, the campaign, and
the observing run respectively. Keeping the tile a pure
statement of the alert's belief is what lets three different
telescopes plan three different responses over the same map
without the map itself taking sides. The radius likewise
states the circle the mass is claimed inside, as the alert
stated it; it is never widened to a telescope field or shrunk
to a detector footprint in this registry.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_gw as vg
from astrovault.coordinates import SkyPosition, resolve_sky_position
from astrovault.errors import conflict
from astrovault.exact_quantities import reject_unknown_fields, scaled_quantity, stated
from astrovault.gw_common import enrich_tile, probability_quantity, require_event_accepting
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, coded_values, field_updater, require_changes
from astrovault.store import Row, Store

TILE_QUANTITY_FIELDS = ("radius_deg", "radius_deg_tenths", "probability_percent", "probability_bps")

_insert = inserter("skymap_tiles", "skymap_tile", enrich=enrich_tile)
_update = field_updater("skymap_tiles", "skymap_tile")


def _guard_reactivation(store: Store, row: Row, status: str) -> None:
    if status == "active":
        _require_probability_room(store, row, int(row["probability_bps"]))
        _require_centre_free(
            store,
            str(row["gw_event_code"]),
            {
                "ra_microarcsec": int(row["ra_microarcsec"]),
                "dec_microarcsec": int(row["dec_microarcsec"]),
            },
            exclude_code=str(row["code"]),
        )


get_tile, list_tiles, set_tile_status = entity_shapes(
    "skymap_tiles",
    "skymap_tile",
    vg.TILE_STATUSES,
    vg.TILE_TRANSITIONS,
    ("code", "notes"),
    enrich=enrich_tile,
    guard=_guard_reactivation,
    filters=(("gw_event_code", None),),
    parent=("gw_event_code", "gw_events", "gw_event"),
)


def active_tiles(store: Store, gw_event_code: str) -> list[Row]:
    """One event's active tiles, enriched, in code order."""
    rows = store.query(
        "SELECT * FROM skymap_tiles WHERE gw_event_code = ? AND status = 'active' " "ORDER BY code",
        (gw_event_code,),
    )
    return [enrich_tile(row) for row in rows]


def _active_probability(store: Store, gw_event_code: str, *, exclude_code: str) -> int:
    row = store.query_one(
        "SELECT COALESCE(SUM(probability_bps), 0) AS total FROM skymap_tiles "
        "WHERE gw_event_code = ? AND status = 'active' AND code <> ?",
        (gw_event_code, exclude_code),
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    return int(row["total"])


def _require_probability_room(store: Store, tile: Row, probability_bps: int) -> None:
    claimed = _active_probability(store, str(tile["gw_event_code"]), exclude_code=str(tile["code"]))
    if claimed + probability_bps > vg.MAX_PROBABILITY_BPS:
        raise conflict(
            "tile_probability_exceeded",
            f"active tiles for {tile['gw_event_code']} already claim {claimed} bps; "
            f"adding {probability_bps} bps exceeds 10000",
        )


def _require_centre_free(
    store: Store, gw_event_code: str, position: dict[str, int], *, exclude_code: str
) -> None:
    holder = store.query_one(
        "SELECT code FROM skymap_tiles WHERE gw_event_code = ? AND status = 'active' "
        "AND ra_microarcsec = ? AND dec_microarcsec = ? AND code <> ?",
        (gw_event_code, position["ra_microarcsec"], position["dec_microarcsec"], exclude_code),
    )
    if holder is not None:
        raise conflict(
            "tile_centre_exists",
            f"active tile {holder['code']} already centres on that position "
            f"for {gw_event_code}",
        )


def _tile_quantities(quantities: dict[str, Any], *, partial: bool) -> dict[str, int]:
    resolved: dict[str, int] = {}
    if not partial or stated(quantities, "radius_deg", "radius_deg_tenths"):
        resolved["radius_deg_tenths"] = scaled_quantity(
            quantities,
            "radius_deg",
            "radius_deg_tenths",
            (vg.MIN_RADIUS_DEG_TENTHS, vg.MAX_RADIUS_DEG_TENTHS),
            vn.parse_decimal_tenths,
        )
    if not partial or stated(quantities, "probability_percent", "probability_bps"):
        probability = probability_quantity(quantities, "probability")
        resolved["probability_bps"] = vn.require_int(
            probability,
            "probability_bps",
            minimum=vg.MIN_TILE_PROBABILITY_BPS,
            maximum=vg.MAX_PROBABILITY_BPS,
        )
    return resolved


def create_tile(
    store: Store,
    *,
    actor: str,
    code: str,
    gw_event_code: str,
    position: SkyPosition,
    status: str = "active",
    notes: str = "",
    **quantities: Any,
) -> Row:
    """Declare one sky-map tile for an event, audited."""
    actor, code, gw_event_code = vt.require_actor_codes(
        actor, code=code, gw_event_code=gw_event_code
    )
    reject_unknown_fields(quantities, TILE_QUANTITY_FIELDS)
    resolved = _tile_quantities(quantities, partial=False)
    centre = resolve_sky_position(position)
    values = coded_values(
        code,
        status=vt.require_choice(status, vg.TILE_STATUSES, "status"),
        gw_event_code=gw_event_code,
        notes=vt.optional_text(notes, "notes"),
        **centre,
        **resolved,
    )
    with store.transaction():
        require_event_accepting(store, gw_event_code, "tiles")
        if values["status"] == "active":
            _require_probability_room(store, values, resolved["probability_bps"])
            _require_centre_free(store, gw_event_code, centre, exclude_code=code)
        return _insert(
            store,
            values,
            actor,
            gw_event=gw_event_code,
            probability_bps=resolved["probability_bps"],
        )


def update_tile(
    store: Store,
    *,
    actor: str,
    code: str,
    position: SkyPosition | None = None,
    notes: str | None = None,
    **quantities: Any,
) -> Row:
    """Correct a tile's centre, radius, or probability claim.

    An active tile's correction re-checks the active probability
    sum and centre uniqueness; a superseded tile corrects freely,
    since it claims nothing until reactivated.
    """
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, TILE_QUANTITY_FIELDS)
    changes: dict[str, Any] = dict(_tile_quantities(quantities, partial=True))
    if position is not None:
        changes.update(resolve_sky_position(position))
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        tile = store.fetch("skymap_tiles", code, "skymap_tile")
        if tile["status"] == "active":
            merged = {**tile, **changes}
            _require_probability_room(store, tile, int(merged["probability_bps"]))
            _require_centre_free(
                store,
                str(tile["gw_event_code"]),
                {
                    "ra_microarcsec": int(merged["ra_microarcsec"]),
                    "dec_microarcsec": int(merged["dec_microarcsec"]),
                },
                exclude_code=code,
            )
        row = _update(store, actor, code, changes)
        return enrich_tile(row)
