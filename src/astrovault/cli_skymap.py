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
_RADIUS_ARGS = (
    ca.opt("--radius-deg", "radius_deg"),
    ca.int_arg("--radius-deg-tenths", dest="radius_deg_tenths"),
)
_PROBABILITY_ARGS = (
    ca.opt("--probability-percent", "probability_percent"),
    ca.int_arg("--probability-bps", dest="probability_bps"),
)
_OFFSET_ARGS = (
    ca.opt("--offset-arcmin", "offset_arcmin"),
    ca.int_arg("--offset-arcmin-tenths", dest="offset_arcmin_tenths"),
)
_MAGNITUDE_ARGS = (
    ca.opt("--magnitude", "magnitude"),
    ca.int_arg("--magnitude-milli", dest="magnitude_milli"),
)
_HOST_DISTANCE_ARGS = (
    ca.opt("--host-distance-mpc", "host_distance_mpc"),
    ca.int_arg("--host-distance-mpc-milli", dest="host_distance_mpc_milli"),
)
_FADING_ARGS = (
    ca.opt("--fading-mag-per-day", "fading_mag_per_day"),
    ca.int_arg("--fading-milli-per-day", dest="fading_milli_per_day"),
)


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
                ca.opt("--fov-radius-deg", "fov_radius_deg"),
                ca.int_arg("--fov-radius-deg-tenths", dest="fov_radius_deg_tenths"),
                ca.int_arg(
                    "--block-minutes", dest="block_minutes", default=vg.DEFAULT_BLOCK_MINUTES
                ),
                ca.int_arg("--max-blocks", dest="max_blocks", default=vg.DEFAULT_PLAN_BLOCKS),
                ca.opt("--target-probability-percent", "target_probability_percent"),
                ca.int_arg("--target-probability-bps", dest="target_probability_bps"),
                ca.opt("--min-altitude-deg", "min_altitude_deg"),
                ca.int_arg("--min-altitude-deg-tenths", dest="min_altitude_deg_tenths"),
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
        cmd.row_command(
            "show", "show one counterpart candidate", counterparts.get_counterpart, (ca.CODE,)
        ),
        cmd.list_command(
            "counterpart candidates",
            counterparts.list_counterparts,
            extra_args=(
                _EVENT_OPT,
                ca.target_arg(required=False),
                ca.opt("--transient", "transient_code"),
            ),
        ),
        cmd.mutate(
            "status",
            "change a counterpart candidate status",
            counterparts.set_counterpart_status,
            (ca.CODE, ca.arg("status", choices=vg.COUNTERPART_STATUSES)),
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
        subparsers,
        "skymap",
        "sky-map tiles, credible regions, and tiling plans",
        *_tile_commands(),
    )
    cg.registry_group(
        subparsers,
        "counterpart",
        "counterpart candidates and vetting",
        *_counterpart_commands(),
    )
