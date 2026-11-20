"""CLI declarations for the ``gw`` group.

Declarations only; domain rules live in ``gw_events``,
``gw_campaigns``, ``gw_campaign_links``, and
``gw_campaign_coverage``. Event and campaign declaration is
``registry-write`` work; assigning telescopes and linking runs is
``scheduling``, because both commit tonight's telescopes; the
campaign coverage report is a read exiting partial while covered
probability is below the campaign target. Exact quantities declare
both spellings -- decimal text and integer units -- as one shared
tuple per quantity, so a flag cannot mean one dest on create and
another on update.

Grouping follows the operator's questions
----------------------------------------
The gw group answers "what alerted, and what are we doing about
it": events first, then the campaigns chasing them. Sky-map tiles
and counterpart candidates have their own groups in
``cli_skymap``, because "where is it" and "what is it" are asked
by different people at different hours than "what alerted".

Thin commands, thick domain
---------------------------
Each command parses its arguments, calls one domain function, and
prints the result. Bounds, vocabularies, probability sums, and
coverage derivation live in the domain modules where tests reach
them without a parser.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import gw_campaign_coverage, gw_campaign_links, gw_campaigns, gw_events
from astrovault import vocab_gw as vg

_EVENT_REQ = ca.req("--event", "gw_event_code")
_EVENT_OPT = ca.opt("--event", "gw_event_code")
_FAR_ARGS = (
    ca.opt("--false-alarm-rate-per-year", "false_alarm_rate_per_year"),
    ca.int_arg("--false-alarm-rate-micro-per-year", dest="false_alarm_rate_micro_per_year"),
)
_SNR_ARGS = (
    ca.opt("--network-snr", "network_snr"),
    ca.int_arg("--network-snr-milli", dest="network_snr_milli"),
)
_DISTANCE_ARGS = (
    ca.opt("--distance-mpc", "distance_mpc"),
    ca.int_arg("--distance-mpc-milli", dest="distance_mpc_milli"),
)
_UNCERTAINTY_ARGS = (
    ca.opt("--distance-uncertainty-mpc", "distance_uncertainty_mpc"),
    ca.int_arg("--distance-uncertainty-mpc-milli", dest="distance_uncertainty_mpc_milli"),
)
_AREA_ARGS = (
    ca.opt("--localisation-area-sq-deg", "localisation_area_sq_deg"),
    ca.int_arg("--localisation-area-sq-deg-tenths", dest="localisation_area_sq_deg_tenths"),
)
_TARGET_ARGS = (
    ca.opt("--target-probability-percent", "target_probability_percent"),
    ca.int_arg("--target-probability-bps", dest="target_probability_bps"),
)


def _probability_args(stem: str) -> tuple[ca.Arg, ca.Arg]:
    flag = stem.replace("_", "-")
    return (
        ca.opt(f"--{flag}-percent", f"{stem}_percent"),
        ca.int_arg(f"--{flag}-bps", dest=f"{stem}_bps"),
    )


_CLASS_ARGS = tuple(arg for name in vg.GW_CLASSES for arg in _probability_args(f"prob_{name}"))
_REMNANT_ARGS = _probability_args("has_remnant")
_EVENT_QUANTITY_ARGS = (
    *_FAR_ARGS,
    *_SNR_ARGS,
    *_DISTANCE_ARGS,
    *_UNCERTAINTY_ARGS,
    *_CLASS_ARGS,
    *_REMNANT_ARGS,
    *_AREA_ARGS,
)


def _event_commands() -> tuple[cmd.Command, ...]:
    """Event declaration, lifecycle, correction, and summary."""
    return (
        cmd.mutate(
            "create",
            "declare a gravitational-wave event",
            gw_events.create_gw_event,
            (
                ca.CODE,
                ca.req("--external-id", "external_id"),
                ca.req("--detected-at", "detected_at"),
                *_EVENT_QUANTITY_ARGS,
                ca.arg("--status", choices=vg.GW_STATUSES, default="candidate"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "gw event",
                "gw events",
                gw_events.get_gw_event,
                gw_events.list_gw_events,
                vg.GW_STATUSES,
                gw_events.set_gw_event_status,
            )
        ),
        cmd.mutate(
            "update",
            "correct an event identifier, detection instant, or quantities",
            gw_events.update_gw_event,
            (
                ca.CODE,
                ca.opt("--external-id", "external_id"),
                ca.opt("--detected-at", "detected_at"),
                *_EVENT_QUANTITY_ARGS,
                ca.opt("--notes"),
            ),
        ),
        cmd.read_command(
            "summary",
            "one event with tile, candidate, and campaign counts",
            gw_events.gw_event_summary,
            (ca.CODE,),
        ),
    )


def _campaign_commands() -> tuple[cmd.Command, ...]:
    """Campaign declaration, assignment, linking, and coverage."""
    return (
        cmd.mutate(
            "campaign-create",
            "declare a follow-up campaign for an event",
            gw_campaigns.create_campaign,
            (
                ca.CODE,
                _EVENT_REQ,
                ca.NAME,
                *_TARGET_ARGS,
                ca.opt("--starts-at", "starts_at"),
                ca.opt("--ends-at", "ends_at"),
                ca.arg("--status", choices=vg.CAMPAIGN_STATUSES, default="planned"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "campaign-show", "show one follow-up campaign", gw_campaigns.get_campaign, (ca.CODE,)
        ),
        cmd.list_command(
            "gw campaigns",
            gw_campaigns.list_campaigns,
            name="campaign-list",
            extra_args=(_EVENT_OPT,),
        ),
        cmd.mutate(
            "campaign-status",
            "change a follow-up campaign status",
            gw_campaigns.set_campaign_status,
            (ca.CODE, ca.arg("status", choices=vg.CAMPAIGN_STATUSES)),
        ),
        cmd.mutate(
            "campaign-update",
            "correct a campaign name, target, or window",
            gw_campaigns.update_campaign,
            (
                ca.CODE,
                ca.opt("--name"),
                *_TARGET_ARGS,
                ca.opt("--starts-at", "starts_at"),
                ca.opt("--ends-at", "ends_at"),
                ca.arg("--clear-window", action="store_true", dest="clear_window"),
                ca.opt("--notes"),
            ),
        ),
        cmd.mutate(
            "campaign-assign",
            "assign a telescope to a campaign",
            gw_campaigns.assign_telescope,
            (ca.CODE, ca.telescope_arg()),
            permission="scheduling",
        ),
        cmd.mutate(
            "campaign-unassign",
            "remove a telescope assignment with no linked runs",
            gw_campaigns.unassign_telescope,
            (ca.CODE, ca.telescope_arg()),
            permission="scheduling",
        ),
        cmd.paged_command(
            "campaign-telescopes",
            "list telescopes assigned to a campaign",
            gw_campaigns.list_campaign_telescopes,
            (ca.CODE,),
        ),
        cmd.mutate(
            "campaign-link-run",
            "link an observing run into a campaign",
            gw_campaign_links.link_observation,
            (
                ca.CODE,
                ca.req("--run", "run_code"),
                ca.opt("--tile", "tile_code"),
                ca.opt("--followup", "followup_code"),
                ca.NOTES,
            ),
            permission="scheduling",
        ),
        cmd.paged_command(
            "campaign-runs",
            "list runs linked into a campaign",
            gw_campaign_links.list_observations,
            (ca.CODE,),
        ),
        cmd.partial_report(
            "campaign-coverage",
            "covered probability and latency (exit 1 below target)",
            gw_campaign_coverage.campaign_coverage,
            (ca.CODE,),
            paged=False,
        ),
    )


def register_gw(subparsers: Any) -> None:
    """Register the gw group."""
    cg.registry_group(
        subparsers,
        "gw",
        "gravitational-wave events and follow-up campaigns",
        *_event_commands(),
        *_campaign_commands(),
    )
