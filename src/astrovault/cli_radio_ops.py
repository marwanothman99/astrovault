"""CLI declarations for the ``radio`` observing group.

Declarations only; domain rules live in ``radio_observations``,
``radio_sensitivity``, and ``radio_rfi``. Observing blocks and
RFI handling declare ``scheduling``: they decide what the array
does tonight and whether interference holds a block. The
sensitivity and spectral-line calculators are reads -- they
state arithmetic over stated inputs and store nothing. The
RFI overlap check declares its partial exit beside the
command, exiting 1 while any observation stands flagged, with
the full report printed either way.

Why calculators share the observing group
----------------------------------------
Sensitivity and line arithmetic sit beside the observation
verbs because they are asked in the same breath -- how long
for this rms, where does the line land -- even though they
store nothing and declare read permission. Splitting them
into a calculator group would scatter the radio surface
across three help listings for a purity no operator asked
for. The permission split still protects the mutations:
recording RFI or moving an observation through its lifecycle
needs scheduling, while anyone who can read can check the
arithmetic before proposing a block.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import radio_observations, radio_rfi, radio_sensitivity
from astrovault import vocab_radio as vr

_FREQUENCY_ARGS = (
    ca.opt("--frequency-mhz", "frequency_mhz"),
    ca.int_arg("--frequency-milli-mhz", dest="frequency_milli_mhz"),
)
_BANDWIDTH_ARGS = (
    ca.opt("--bandwidth-mhz", "bandwidth_mhz"),
    ca.int_arg("--bandwidth-milli-mhz", dest="bandwidth_milli_mhz"),
)
_SEFD_ARGS = (ca.opt("--sefd-jy", "sefd_jy"), ca.int_arg("--sefd-milli-jy", dest="sefd_milli_jy"))
_ARRAY_OPT = ca.opt("--array", "array_code")
_RFI_FIELDS = {"event_id": "id"}


def _observation_commands() -> tuple[cmd.Command, ...]:
    """Radio observing blocks: declare, inspect, move, correct."""
    return (
        cmd.mutate(
            "create",
            "declare a radio observation on an array",
            radio_observations.create_observation,
            (
                ca.CODE,
                ca.req("--array", "array_code"),
                ca.target_arg(),
                ca.opt("--run", "run_code"),
                *_FREQUENCY_ARGS,
                *_BANDWIDTH_ARGS,
                *_SEFD_ARGS,
                ca.int_arg("--integration-minutes", required=True, dest="integration_minutes"),
                ca.req("--starts-at", "starts_at"),
                ca.req("--ends-at", "ends_at"),
                ca.int_arg("--polarisations", dest="polarisations", default=2),
                ca.arg("--status", choices=vr.OBSERVATION_STATUSES, default="scheduled"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "radio observation",
                "radio observations",
                radio_observations.get_observation,
                radio_observations.list_observations,
                vr.OBSERVATION_STATUSES,
                radio_observations.set_observation_status,
                list_extra=(_ARRAY_OPT, ca.target_arg(required=False), ca.opt("--run", "run_code")),
            )
        ),
        cmd.mutate(
            "update",
            "correct band, window, integration, or links",
            radio_observations.update_observation,
            (
                ca.CODE,
                *_FREQUENCY_ARGS,
                *_BANDWIDTH_ARGS,
                *_SEFD_ARGS,
                ca.arg("--clear-sefd", action="store_true", dest="clear_sefd"),
                ca.int_arg("--integration-minutes", dest="integration_minutes"),
                ca.opt("--starts-at", "starts_at"),
                ca.opt("--ends-at", "ends_at"),
                ca.opt("--run", "run_code"),
                ca.arg("--clear-run", action="store_true", dest="clear_run"),
                ca.int_arg("--polarisations", dest="polarisations"),
                ca.opt("--notes"),
            ),
        ),
    )


def _calculator_commands() -> tuple[cmd.Command, ...]:
    """Sensitivity and spectral-line calculators, both reads."""
    return (
        cmd.read_command(
            "sensitivity",
            "radiometer rms and required integration for a target rms",
            radio_sensitivity.sensitivity_report,
            (
                *_SEFD_ARGS,
                *_BANDWIDTH_ARGS,
                ca.int_arg("--integration-minutes", dest="integration_minutes"),
                ca.int_arg("--polarisations", dest="polarisations", default=2),
                ca.int_arg("--target-rms-micro-jy", dest="target_rms_micro_jy"),
            ),
        ),
        cmd.read_command(
            "line",
            "spectral-line redshift, radio velocity, and resolution",
            radio_sensitivity.line_report,
            (
                ca.opt("--rest-frequency-mhz", "rest_frequency_mhz"),
                ca.int_arg("--rest-frequency-milli-mhz", dest="rest_frequency_milli_mhz"),
                ca.opt("--observed-frequency-mhz", "observed_frequency_mhz"),
                ca.int_arg("--observed-frequency-milli-mhz", dest="observed_frequency_milli_mhz"),
                ca.opt("--channel-width-mhz", "channel_width_mhz"),
                ca.int_arg("--channel-width-milli-mhz", dest="channel_width_milli_mhz"),
            ),
        ),
    )


def _rfi_commands() -> tuple[cmd.Command, ...]:
    """RFI recording, lifecycle, and the overlap report."""
    return (
        cmd.mutate(
            "rfi-record",
            "record an RFI event against a site and/or array",
            radio_rfi.record_rfi_event,
            (
                ca.site_arg(required=False),
                _ARRAY_OPT,
                ca.req("--starts-at", "starts_at"),
                ca.req("--ends-at", "ends_at"),
                ca.opt("--frequency-min-mhz", "frequency_min_mhz"),
                ca.int_arg("--frequency-min-milli-mhz", dest="frequency_min_milli_mhz"),
                ca.opt("--frequency-max-mhz", "frequency_max_mhz"),
                ca.int_arg("--frequency-max-milli-mhz", dest="frequency_max_milli_mhz"),
                ca.opt("--strength-db", "strength_db"),
                ca.int_arg("--strength-db-tenths", dest="strength_db_tenths"),
                ca.arg("--source", choices=vr.RFI_SOURCES, default="unknown"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "rfi-show", "show one RFI event", radio_rfi.get_rfi_event, (ca.ID,), fields=_RFI_FIELDS
        ),
        cmd.paged_command(
            "rfi-list",
            "list RFI events, oldest first",
            radio_rfi.list_rfi_events,
            (
                ca.site_arg(required=False),
                _ARRAY_OPT,
                ca.choice("--status", vr.RFI_STATUSES),
                ca.choice("--source", vr.RFI_SOURCES),
            ),
        ),
        cmd.mutate(
            "rfi-mitigate",
            "mark an RFI event mitigated",
            radio_rfi.mitigate_rfi_event,
            (ca.ID,),
            fields=_RFI_FIELDS,
        ),
        cmd.mutate(
            "rfi-reopen",
            "reopen a mitigated RFI event",
            radio_rfi.reopen_rfi_event,
            (ca.ID,),
            fields=_RFI_FIELDS,
        ),
        cmd.partial_report(
            "rfi-check",
            "flag observations overlapping RFI (exit 1 while any flagged)",
            radio_rfi.rfi_overlap_report,
            (
                ca.opt("--observation", "observation_code"),
                _ARRAY_OPT,
                ca.arg("--include-mitigated", action="store_true", dest="include_mitigated"),
            ),
        ),
    )


def register_radio(subparsers: Any) -> None:
    """Register the radio observing group."""
    cg.scheduling_group(
        subparsers,
        "radio",
        "radio observations, sensitivity, spectral lines, and RFI",
        *_observation_commands(),
        *_calculator_commands(),
        *_rfi_commands(),
    )
