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
The operator sequence
---------------------
On alert night the group is read top to bottom: declare the
event from the circular, declare its tiles in the skymap
group, open a campaign, assign the telescopes that can see the
localisation, link the runs as they are booked, and read
coverage until the target is met or the sky brightens. Every
step is a separate command because every step is a separate
decision, often by a separate person, and the audit trail
should show who decided what rather than folding the night
into one transaction nobody can unpick. Exact-unit flags sit
beside every decimal flag so a script replaying a circular can
state integer basis points and milli-megaparsecs without
floating-point transcription, while a human at a terminal
states the decimal the circular printed.

Partial answers at the terminal
-------------------------------
Three gw commands exit partial rather than success when the
answer is honest but incomplete: campaign coverage below its
target, and in the sibling groups the credible-region report
below ninety percent, the tiling plan below its target, and
the vetting report for a weak or rejected candidate. A script
driving the night can therefore branch on the exit code alone
-- keep pointing, declare more tiles, vet the next candidate --
without parsing the payload to discover that the work is not
done. Refusals remain exit two and success exit zero, so the
three states an operator script must distinguish never share a
code. The payload still states the exact figures beside the
partial exit, because the human reading the log at dawn needs
the numbers the script branched on.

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
_FAR_ARGS = ca.quantity_pair("--false-alarm-rate-per-year", "--false-alarm-rate-micro-per-year")
_SNR_ARGS = ca.quantity_pair("--network-snr", "--network-snr-milli")
_DISTANCE_ARGS = ca.quantity_pair("--distance-mpc", "--distance-mpc-milli")
_UNCERTAINTY_ARGS = ca.quantity_pair(
    "--distance-uncertainty-mpc", "--distance-uncertainty-mpc-milli"
)
_AREA_ARGS = ca.quantity_pair("--localisation-area-sq-deg", "--localisation-area-sq-deg-tenths")
_TARGET_ARGS = ca.quantity_pair("--target-probability-percent", "--target-probability-bps")


def _probability_args(stem: str) -> tuple[ca.Arg, ca.Arg]:
    flag = stem.replace("_", "-")
    return ca.quantity_pair(f"--{flag}-percent", f"--{flag}-bps")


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
