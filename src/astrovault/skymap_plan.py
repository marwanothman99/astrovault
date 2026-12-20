"""Greedy tiling plans for one telescope field of view.

The planner answers the night question: given this event's tiles,
this telescope at its site, this instant, and a field-of-view
radius, which pointings cover the most probability before the
target is reached or the block budget runs out? Tiles first pass
the observable filter -- centre altitude at or above the stated
minimum and the Sun at or below the stated twilight depression,
the same darkness and altitude geometry the visibility engine
uses -- because a pointing below the horizon covers nothing no
matter its density. Observable tiles then rank by probability
density, exact fraction of mass over squared radius, with mass
and then code breaking ties, and the greedy walk takes each
uncovered tile in that order as a pointing centre. A pointing
covers every observable tile whose centre lies within the
field-of-view radius of the pointing centre; covered tiles leave
the walk, so later pointings never re-claim their mass.

Blocks are sequential from the stated instant, each the stated
block minutes, and the plan reports covered probability, the
uncovered remainder against certainty, the probability that was
unobservable at the instant, and total minutes. ``ok`` is true
when covered probability reaches the target; the CLI exits
partial while it does not, with the full plan printed either way.

Approximations, named
---------------------
Observability is judged once, at the plan instant, for every
block: a tile setting during block three is not re-judged, because
the plan is a starting order for the night, not a schedule, and
re-planning as the sky turns is one command away. Coverage counts
a tile whole when its centre falls inside the field of view; a
tile straddling the field edge is counted by its centre alone.
Both approximations are stated in the payload, matching how the
rest of the network names its planning-grade geometry.

Why density, not mass
---------------------
Ranking by mass alone sends the first pointing to a huge diffuse
tile while a compact tile holding slightly less mass in a tenth
of the area waits. Density is the probability bought per square
degree of field, which is the scarce resource a telescope spends.
The greedy walk is deterministic: same registry, same instant,
same plan, so two operators planning the same night do not argue
from different orders.
Choosing the twilight level
---------------------------
The plan defaults to astronomical twilight because counterpart
searches are faint-object work and a sky that is merely civilly
dark washes out the magnitudes that decide vetting. An operator
chasing a bright, fast-fading candidate may state civil or
nautical twilight and buy earlier blocks at the price of sky
brightness; the plan records which level judged darkness, so a
plan made at civil twilight is never later read as if it had
promised an astronomical sky. The minimum altitude is the
operator's other lever: raising it keeps pointings out of the
worst extinction and the dome's horizon obstructions, at the
price of tiles rejected until they climb.

Why density, and its limits
---------------------------
Ranking by probability density spends the first blocks where
each pointing buys the most probability, which is the right
greedy answer while the counterpart is fading by the hour. It
is not a global optimum: a slightly less dense tile whose
field also covers two neighbours can beat the densest tile
alone, and the greedy walk only discovers that when the
pointing is placed. The plan therefore states covered and
uncovered probability exactly, so the operator can judge the
greedy answer against the target rather than trusting the
ordering. Block length is uniform because slew and readout
overheads live in the observing run, not in the plan; a plan
that needs variable depth states it by running two plans at
two block lengths over the same map.

"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from astrovault import astro, astro_bodies
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_gw as vg
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.exact_quantities import reject_unknown_fields, scaled_quantity, stated
from astrovault.gw_common import probability_quantity, tile_density_fraction
from astrovault.skymap_tiles import active_tiles
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime
from astrovault.vocab_operations import TWILIGHT_LEVELS

PLAN_QUANTITY_FIELDS = (
    "fov_radius_deg",
    "fov_radius_deg_tenths",
    "target_probability_percent",
    "target_probability_bps",
    "min_altitude_deg",
    "min_altitude_deg_tenths",
)


def _centre_degrees(tile: Row) -> tuple[float, float]:
    return (
        int(tile["ra_microarcsec"]) / MICROARCSEC_PER_DEGREE,
        int(tile["dec_microarcsec"]) / MICROARCSEC_PER_DEGREE,
    )


def _observable(
    tiles: list[Row],
    *,
    latitude_deg: float,
    longitude_deg: float,
    moment: Any,
    min_altitude_deg: float,
    dark: bool,
) -> tuple[list[Row], list[dict[str, Any]]]:
    observable: list[Row] = []
    rejected: list[dict[str, Any]] = []
    for tile in tiles:
        ra_deg, dec_deg = _centre_degrees(tile)
        altitude = astro.altitude_degrees(moment, latitude_deg, longitude_deg, ra_deg, dec_deg)
        tile["altitude_deg"] = astro.rounded(altitude)
        if not dark:
            rejected.append({"code": tile["code"], "reason": "not_dark"})
        elif altitude < min_altitude_deg:
            rejected.append({"code": tile["code"], "reason": "below_min_altitude"})
        else:
            observable.append(tile)
    return observable, rejected


def _density_order(tiles: list[Row]) -> list[Row]:
    return sorted(
        tiles,
        key=lambda tile: (
            -tile_density_fraction(int(tile["probability_bps"]), int(tile["radius_deg_tenths"])),
            -int(tile["probability_bps"]),
            str(tile["code"]),
        ),
    )


def tiling_plan(
    store: Store,
    *,
    gw_event_code: str,
    telescope_code: str,
    at: str,
    block_minutes: int = vg.DEFAULT_BLOCK_MINUTES,
    max_blocks: int = vg.DEFAULT_PLAN_BLOCKS,
    twilight_level: str = "astronomical",
    **quantities: Any,
) -> dict[str, Any]:
    """Greedy density-ordered tiling plan; partial while under target."""
    gw_event_code, telescope_code = vt.require_codes(
        gw_event_code=gw_event_code, telescope_code=telescope_code
    )
    reject_unknown_fields(quantities, PLAN_QUANTITY_FIELDS)
    moment = parse_datetime(at, "at")
    block_minutes = vn.require_int(
        block_minutes, "block_minutes", minimum=vg.MIN_BLOCK_MINUTES, maximum=vg.MAX_BLOCK_MINUTES
    )
    max_blocks = vn.require_int(
        max_blocks, "max_blocks", minimum=vg.MIN_PLAN_BLOCKS, maximum=vg.MAX_PLAN_BLOCKS
    )
    twilight_level = vt.require_choice(twilight_level, TWILIGHT_LEVELS, "twilight_level")
    fov_radius_tenths = scaled_quantity(
        quantities,
        "fov_radius_deg",
        "fov_radius_deg_tenths",
        (vg.MIN_RADIUS_DEG_TENTHS, vg.MAX_RADIUS_DEG_TENTHS),
        vn.parse_decimal_tenths,
    )
    target_bps = (
        probability_quantity(quantities, "target_probability")
        if stated(quantities, "target_probability_percent", "target_probability_bps")
        else vg.DEFAULT_TARGET_PROBABILITY_BPS
    )
    target_bps = vn.require_int(
        target_bps,
        "target_probability_bps",
        minimum=vg.MIN_TARGET_PROBABILITY_BPS,
        maximum=vg.MAX_TARGET_PROBABILITY_BPS,
    )
    min_altitude_tenths = (
        scaled_quantity(
            quantities,
            "min_altitude_deg",
            "min_altitude_deg_tenths",
            (vg.MIN_ALTITUDE_DEG_TENTHS, vg.MAX_ALTITUDE_DEG_TENTHS),
            vn.parse_decimal_tenths,
        )
        if stated(quantities, "min_altitude_deg", "min_altitude_deg_tenths")
        else vg.DEFAULT_MIN_ALTITUDE_DEG_TENTHS
    )
    store.fetch("gw_events", gw_event_code, "gw_event")
    telescope = store.fetch("telescopes", telescope_code, "telescope")
    site = store.fetch("sites", str(telescope["site_code"]), "site")
    latitude_deg = float(site["latitude_deg"])
    longitude_deg = float(site["longitude_deg"])
    sun_altitude = astro_bodies.solar_altitude_degrees(moment, latitude_deg, longitude_deg)
    depression = astro_bodies.TWILIGHT_DEPRESSIONS[twilight_level]
    dark = sun_altitude <= -depression
    tiles = active_tiles(store, gw_event_code)
    observable, rejected = _observable(
        tiles,
        latitude_deg=latitude_deg,
        longitude_deg=longitude_deg,
        moment=moment,
        min_altitude_deg=min_altitude_tenths / 10.0,
        dark=dark,
    )
    fov_radius_deg = fov_radius_tenths / 10.0
    covered: set[str] = set()
    covered_bps = 0
    blocks: list[dict[str, Any]] = []
    for tile in _density_order(observable):
        if len(blocks) >= max_blocks or covered_bps >= target_bps:
            break
        if str(tile["code"]) in covered:
            continue
        centre_ra, centre_dec = _centre_degrees(tile)
        claimed: list[str] = []
        claimed_bps = 0
        for other in observable:
            if str(other["code"]) in covered:
                continue
            other_ra, other_dec = _centre_degrees(other)
            separation = astro.angular_separation_degrees(
                centre_ra, centre_dec, other_ra, other_dec
            )
            if separation <= fov_radius_deg:
                claimed.append(str(other["code"]))
                claimed_bps += int(other["probability_bps"])
        covered.update(claimed)
        covered_bps += claimed_bps
        starts = moment + timedelta(minutes=block_minutes * len(blocks))
        blocks.append(
            {
                "sequence": len(blocks) + 1,
                "tile_code": tile["code"],
                "ra_deg": tile["ra_deg"],
                "dec_deg": tile["dec_deg"],
                "altitude_deg": tile["altitude_deg"],
                "starts_at": format_datetime(starts),
                "ends_at": format_datetime(starts + timedelta(minutes=block_minutes)),
                "minutes": block_minutes,
                "covered_tile_codes": sorted(claimed),
                "block_probability_bps": claimed_bps,
                "cumulative_probability_bps": covered_bps,
            }
        )
    total_bps = sum(int(tile["probability_bps"]) for tile in tiles)
    observable_bps = sum(int(tile["probability_bps"]) for tile in observable)
    return {
        "gw_event_code": gw_event_code,
        "telescope_code": telescope_code,
        "site_code": site["code"],
        "at": format_datetime(moment),
        "twilight_level": twilight_level,
        "sun_altitude_deg": astro.rounded(sun_altitude),
        "dark": dark,
        "min_altitude_deg_tenths": min_altitude_tenths,
        "fov_radius_deg_tenths": fov_radius_tenths,
        "target_probability_bps": target_bps,
        "total_probability_bps": total_bps,
        "observable_probability_bps": observable_bps,
        "unobservable_probability_bps": total_bps - observable_bps,
        "covered_probability_bps": covered_bps,
        "uncovered_remainder_bps": 10_000 - covered_bps,
        "uncovered_tile_probability_bps": total_bps - covered_bps,
        "blocks": blocks,
        "block_count": len(blocks),
        "total_minutes": block_minutes * len(blocks),
        "rejected_tiles": rejected,
        "approximation": (
            "observability judged at the plan instant; a tile counts whole "
            "when its centre lies within the field-of-view radius"
        ),
        "ok": covered_bps >= target_bps,
    }
