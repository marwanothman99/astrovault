"""CLI surface for astronomy, visibility, and queue scheduling."""

from __future__ import annotations

from typing import Any

from astrovault import astro_queries, queue_schedule
from astrovault import cli_common as cc

_CANDIDATE_ARG = cc.arg(
    "--candidate",
    action="append",
    default=None,
    dest="candidates",
    metavar="CODE:MINUTES[:PRIORITY]",
    help="candidate target; repeatable (default: derive from planned targets)",
)


def register_astro(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "astro",
        "astronomy calculations (planning-grade approximations)",
        cc.read_command(
            "lst",
            "GMST and local sidereal time at an instant",
            astro_queries.lst_report,
            args=(
                cc.site_arg(required=False),
                cc.arg("--longitude", type=float, default=None, dest="longitude_deg"),
                cc.arg("--at", default=None, help="UTC instant (default: now)"),
            ),
            kind="report",
        ),
        cc.read_command(
            "altaz",
            "altitude/azimuth of a target or coordinates from a site",
            astro_queries.altaz_report,
            args=(
                cc.site_arg(),
                cc.target_arg(required=False),
                cc.arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                cc.arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                cc.arg("--at", default=None, help="UTC instant (default: now)"),
            ),
            kind="report",
        ),
        cc.read_command(
            "separation",
            "angular separation between two targets",
            astro_queries.separation_report,
            args=(cc.arg("target_a"), cc.arg("target_b")),
            kind="report",
        ),
        cc.read_command(
            "twilight",
            "sunset and civil/nautical/astronomical twilight for a night",
            astro_queries.twilight_query,
            args=(
                cc.site_arg(),
                cc.date_arg(),
            ),
            kind="report",
        ),
        cc.read_command(
            "moon",
            "Moon age, illumination, phase, and position",
            astro_queries.moon_report,
            args=(
                cc.arg("--at", default=None, help="UTC instant (default: now)"),
                cc.target_arg(required=False),
            ),
            kind="report",
        ),
    )
    cc.add_group(
        subparsers,
        "visibility",
        "target visibility reports",
        cc.read_command(
            "target",
            "transit, rise/set, and dark visible minutes for one night",
            astro_queries.visibility_query,
            args=(
                cc.arg("target_code"),
                cc.site_arg(),
                cc.date_arg(),
                cc.arg("--min-altitude", type=float, default=None, dest="min_altitude_deg"),
            ),
            kind="report",
        ),
    )
    cc.add_group(
        subparsers,
        "schedule",
        "queue scheduling assistant",
        cc.read_command(
            "suggest",
            "propose an ordered block plan for one night (no writes)",
            queue_schedule.suggest_schedule,
            args=(
                cc.telescope_arg(),
                cc.date_arg(),
                cc.arg("--allocation", type=int, default=None, dest="allocation_id"),
                _CANDIDATE_ARG,
            ),
            kind="report",
            exit_code=cc.exit_if("unscheduled"),
        ),
        cc.Command(
            "apply",
            "book the suggested plan as a run with its target plan",
            queue_schedule.apply_schedule,
            args=(
                cc.arg("run_code"),
                cc.telescope_arg(),
                cc.date_arg(),
                cc.arg("--allocation", type=int, required=True, dest="allocation_id"),
                cc.arg("--observer", required=True, dest="observer_code"),
                cc.instrument_arg(required=False),
                _CANDIDATE_ARG,
            ),
            kind="report",
            permission="scheduling",
        ),
    )
