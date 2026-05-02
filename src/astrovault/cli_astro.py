"""CLI surface for astronomy, visibility, and queue scheduling."""

from __future__ import annotations

from typing import Any

from astrovault import astro_queries, queue_schedule
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg

_CANDIDATE_ARG = ca.arg(
    "--candidate",
    action="append",
    default=None,
    dest="candidates",
    metavar="CODE:MINUTES[:PRIORITY]",
    help="candidate target; repeatable (default: derive from planned targets)",
)


def register_astro(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "astro",
        "astronomy calculations (planning-grade approximations)",
        cmd.read_command(
            "lst",
            "GMST and local sidereal time at an instant",
            astro_queries.lst_report,
            (
                ca.site_arg(required=False),
                ca.arg("--longitude", type=float, default=None, dest="longitude_deg"),
                ca.arg("--at", default=None, help="UTC instant (default: now)"),
            ),
        ),
        cmd.read_command(
            "altaz",
            "altitude/azimuth of a target or coordinates from a site",
            astro_queries.altaz_report,
            (
                ca.site_arg(),
                ca.target_arg(required=False),
                ca.arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                ca.arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                ca.arg("--at", default=None, help="UTC instant (default: now)"),
            ),
        ),
        cmd.read_command(
            "separation",
            "angular separation between two targets",
            astro_queries.separation_report,
            (ca.arg("target_a"), ca.arg("target_b")),
        ),
        cmd.read_command(
            "twilight",
            "sunset and civil/nautical/astronomical twilight for a night",
            astro_queries.twilight_query,
            (ca.site_arg(), ca.date_arg()),
        ),
        cmd.read_command(
            "moon",
            "Moon age, illumination, phase, and position",
            astro_queries.moon_report,
            (
                ca.arg("--at", default=None, help="UTC instant (default: now)"),
                ca.target_arg(required=False),
            ),
        ),
    )
    cg.add_group(
        subparsers,
        "visibility",
        "target visibility reports",
        cmd.read_command(
            "target",
            "transit, rise/set, and dark visible minutes for one night",
            astro_queries.visibility_query,
            (
                ca.arg("target_code"),
                ca.site_arg(),
                ca.date_arg(),
                ca.arg("--min-altitude", type=float, default=None, dest="min_altitude_deg"),
            ),
        ),
    )
    cg.add_group(
        subparsers,
        "schedule",
        "queue scheduling assistant",
        cmd.read_command(
            "suggest",
            "propose an ordered block plan for one night (no writes)",
            queue_schedule.suggest_schedule,
            (
                ca.telescope_arg(),
                ca.date_arg(),
                ca.int_arg("--allocation", dest="allocation_id"),
                _CANDIDATE_ARG,
            ),
            exit_code=cmd.exit_if("unscheduled"),
        ),
        cmd.mutate_report(
            "apply",
            "book the suggested plan as a run with its target plan",
            queue_schedule.apply_schedule,
            (
                ca.arg("run_code"),
                ca.telescope_arg(),
                ca.date_arg(),
                ca.int_arg("--allocation", required=True, dest="allocation_id"),
                ca.req("--observer", "observer_code"),
                ca.instrument_arg(required=False),
                _CANDIDATE_ARG,
            ),
            permission="scheduling",
        ),
    )
