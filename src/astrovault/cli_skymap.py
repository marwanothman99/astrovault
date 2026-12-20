"""CLI declarations for the ``skymap`` and ``counterpart`` groups.

Declarations only; domain rules live in ``skymap_tiles``,
``skymap_coverage``, ``skymap_plan``, and ``counterparts``. Tile
and candidate declaration is ``registry-write`` work. The coverage
report exits partial while the 90 percent credible region cannot
be stated, the tiling plan while covered probability is below its
target, and the vetting report while a candidate is rejected or
scores below half -- each declared beside its command so the
command reference states the partial contract.

Thin commands, thick domain
---------------------------
Each command parses its arguments, calls one domain function, and
prints the result. Probability sums, credible ranking, greedy
density order, and vetting tiers live in the domain modules where
tests reach them without a parser. Exact quantities declare both
spellings -- decimal text and integer units -- as one shared tuple
per quantity.
Two groups, two questions
-------------------------
Tiles and candidates are separate groups because they are
separate questions asked at separate hours. The skymap group
answers where the source might be and where telescopes should
point; it is read by whoever is planning the night. The
counterpart group answers what the source turned out to be; it
is read by whoever is vetting candidates against host galaxies
and fading rates. Merging them would put probability-density
planning and kilonova vetting behind one help listing, and the
operator at 3 a.m. would scroll past the wrong half. The event
itself lives in the gw group with its campaigns, because the
alert and the response to it are one operational story.

Exact spellings on the command line
----------------------------------
Every quantity flag in these groups comes in a decimal and an
exact-integer spelling, declared as one pair so the two can
never drift apart. The decimal spelling is for the human
copying a circular at the terminal; the exact spelling is for
the script replaying that circular later, stating basis points
and tenths directly so no binary floating point ever touches
the record. Giving both spellings for one quantity is refused
by the domain, not silently resolved, because two different
statements of one quantity mean somebody transcribed wrongly
and the registry should say so rather than guess which.

"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import counterparts, skymap_coverage, skymap_plan, skymap_tiles
from astrovault import vocab_gw as vg
from astrovault.vocab_operations import TWILIGHT_LEVELS

_EVENT_REQ = ca.req("--event", "gw_event_code")
_EVENT_OPT = ca.opt("--event", "gw_event_code")
_RADIUS_ARGS = ca.quantity_pair("--radius-deg", "--radius-deg-tenths")
_PROBABILITY_ARGS = ca.quantity_pair("--probability-percent", "--probability-bps")
_OFFSET_ARGS = ca.quantity_pair("--offset-arcmin", "--offset-arcmin-tenths")
_MAGNITUDE_ARGS = ca.quantity_pair("--magnitude", "--magnitude-milli")
_HOST_DISTANCE_ARGS = ca.quantity_pair("--host-distance-mpc", "--host-distance-mpc-milli")
_FADING_ARGS = ca.quantity_pair("--fading-mag-per-day", "--fading-milli-per-day")
_FOV_ARGS = ca.quantity_pair("--fov-radius-deg", "--fov-radius-deg-tenths")
_TARGET_ARGS = ca.quantity_pair("--target-probability-percent", "--target-probability-bps")
_ALTITUDE_ARGS = ca.quantity_pair("--min-altitude-deg", "--min-altitude-deg-tenths")


def _tile_commands() -> tuple[cmd.Command, ...]:
    """Tile declaration, lifecycle, correction, coverage, and plan."""
    return (
        cmd.mutate(
            "create",
            "declare a sky-map tile for an event",
            skymap_tiles.create_tile,
            (
                ca.CODE,
                _EVENT_REQ,
                *ca.SKY_POSITION_ARGS,
                *_RADIUS_ARGS,
                *_PROBABILITY_ARGS,
                ca.arg("--status", choices=vg.TILE_STATUSES, default="active"),
                ca.NOTES,
            ),
            omit=ca.SKY_POSITION_DESTS,
            derived={"position": ca.sky_position_from_args},
        ),
        *cg.entity_commands(
            cg.Entity(
                "skymap tile",
                "skymap tiles",
                skymap_tiles.get_tile,
                skymap_tiles.list_tiles,
                vg.TILE_STATUSES,
                skymap_tiles.set_tile_status,
                list_extra=(_EVENT_OPT,),
            )
        ),
        cmd.mutate(
            "update",
            "correct a tile centre, radius, or probability",
            skymap_tiles.update_tile,
            (ca.CODE, *ca.SKY_POSITION_ARGS, *_RADIUS_ARGS, *_PROBABILITY_ARGS, ca.opt("--notes")),
            omit=ca.SKY_POSITION_DESTS,
            derived={"position": ca.optional_sky_position_from_args},
        ),
        cmd.partial_report(
            "coverage",
            "cumulative coverage and credible regions (exit 1 below 90 percent)",
            skymap_coverage.coverage_report,
            (_EVENT_REQ,),
        ),
        cmd.partial_report(
            "plan",
            "greedy tiling plan for a telescope field (exit 1 below target)",
            skymap_plan.tiling_plan,
            (
                _EVENT_REQ,
                ca.telescope_arg(),
                ca.req("--at", "at"),
                *_FOV_ARGS,
                ca.int_arg(
                    "--block-minutes", dest="block_minutes", default=vg.DEFAULT_BLOCK_MINUTES
                ),
                ca.int_arg("--max-blocks", dest="max_blocks", default=vg.DEFAULT_PLAN_BLOCKS),
                *_TARGET_ARGS,
                *_ALTITUDE_ARGS,
                ca.arg("--twilight-level", choices=TWILIGHT_LEVELS, default="astronomical"),
            ),
            paged=False,
        ),
    )


def _counterpart_commands() -> tuple[cmd.Command, ...]:
    """Candidate declaration, lifecycle, correction, and vetting."""
    return (
        cmd.mutate(
            "create",
            "declare a counterpart candidate for an event",
            counterparts.create_counterpart,
            (
                ca.CODE,
                _EVENT_REQ,
                ca.target_arg(required=False),
                ca.opt("--transient", "transient_code"),
                ca.req("--detected-at", "detected_at"),
                *_OFFSET_ARGS,
                *_MAGNITUDE_ARGS,
                ca.text_arg("--host-galaxy", dest="host_galaxy"),
                *_HOST_DISTANCE_ARGS,
                ca.int_arg(
                    "--distance-tolerance-bps",
                    dest="distance_tolerance_bps",
                    default=vg.DEFAULT_TOLERANCE_BPS,
                ),
                *_FADING_ARGS,
                ca.arg("--status", choices=vg.COUNTERPART_STATUSES, default="candidate"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "counterpart candidate",
                "counterpart candidates",
                counterparts.get_counterpart,
                counterparts.list_counterparts,
                vg.COUNTERPART_STATUSES,
                counterparts.set_counterpart_status,
                list_extra=(
                    _EVENT_OPT,
                    ca.target_arg(required=False),
                    ca.opt("--transient", "transient_code"),
                ),
            )
        ),
        cmd.mutate(
            "update",
            "correct a candidate's vetting inputs",
            counterparts.update_counterpart,
            (
                ca.CODE,
                ca.opt("--detected-at", "detected_at"),
                *_OFFSET_ARGS,
                *_MAGNITUDE_ARGS,
                ca.opt("--host-galaxy", "host_galaxy"),
                *_HOST_DISTANCE_ARGS,
                ca.int_arg("--distance-tolerance-bps", dest="distance_tolerance_bps"),
                *_FADING_ARGS,
                ca.opt("--notes"),
            ),
        ),
        cmd.partial_report(
            "vet",
            "vetting checklist and score (exit 1 while weak or rejected)",
            counterparts.vetting_report,
            (ca.CODE,),
            paged=False,
        ),
    )


def register_skymap(subparsers: Any) -> None:
    """Register the skymap and counterpart groups."""
    cg.registry_group(
        subparsers, "skymap", "sky-map tiles, credible regions, and tiling plans", *_tile_commands()
    )
    cg.registry_group(
        subparsers, "counterpart", "counterpart candidates and vetting", *_counterpart_commands()
    )
