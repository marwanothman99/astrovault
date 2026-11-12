"""CLI declarations for the ``ao`` group.

Declarations only; domain rules live in ``ao_systems``,
``ao_performance``, ``ao_sessions``, ``ao_budgets``, and
``ao_model``. Hardware and budget declaration is ``registry-write``
work; recording performance and running sessions is ``scheduling``,
because both state what the system did tonight; calculators and
the budget comparison are reads, with the comparison declaring its
partial exit beside the command -- it exits 1 while the measured
residual is over budget or no measurement exists. Exact quantities
declare both spellings -- decimal text and integer units -- as one
shared tuple per quantity, so a flag cannot mean one dest on create
and another on update.

Grouping follows the operator's questions
----------------------------------------
The ao group answers "how is correction performing": systems,
performance rows, sessions, budgets, and the calculators. The
guide-star group answers "what are we correcting on", and the laser
group answers "may we propagate, and did we". Splitting laser safety
into its own group with its own permission is the important boundary:
registry writers may declare hardware all day, but shutter and
propagation commands require the safety permission, and a group-level
default makes that boundary impossible to forget when adding a
command later.

Calculators live beside the records they interpret
-------------------------------------------------
Predict, required-residual, and fitting are pure arithmetic with no
store access, yet they sit in the ao group rather than a generic
calc group because their inputs are AO quantities with AO bounds and
their outputs are read against AO records. Keeping them here means
the help text, the bounds, and the approximation warnings travel
with the domain they belong to.

Thin commands, thick domain
---------------------------
Each command parses its arguments, calls one domain function, and
prints the result. Bounds, vocabularies, overlap rules, and gate
logic live in the domain modules where tests reach them without a
parser, and the command layer adds nothing but spelling: flag names,
help text, and permission defaults. A behaviour that can only be
reached through the CLI is a behaviour the next interface -- an
importer, a scheduler -- would have to reimplement, so there are
none.

Help text states units at the flag
----------------------------------
Every quantity flag names its unit or its exact-integer spelling,
because the moment of typing is the moment a unit mistake is
cheapest to prevent. An operator who reads "--seeing-arcsec" beside
"--seeing-milli-arcsec" is reminded that both spellings exist and
that stating both is refused, without consulting documentation
mid-shift.

Session commands sit with performance commands
---------------------------------------------
Recording performance and declaring the session it belongs to are
adjacent acts in the night workflow, so their commands are adjacent
in the group listing. The aggregate a session reports is computed
from the same rows the performance commands record, and keeping the
two command families together makes that relationship discoverable
from the help alone.

Budget comparison is a read that can exit partial
-------------------------------------------------
Comparing a budget mutates nothing, yet exits as a partial answer
when over budget or unmeasured. Exit codes describe the answer's
favourability for scripting, not whether the command wrote; the
command reference declares this so nobody mistakes exit 1 for a
failure to run.

Calculator commands need no database
-----------------------------------
Predict, required-residual, and fitting answer from their arguments
alone, so they work on a laptop with no registry copy -- the
proposal-writing case. They still validate against the domain
bounds, because an out-of-range input is a typo wherever it is typed.

List commands page like the rest of the registry
-------------------------------------------------
AO lists accept the shared limit, offset, status, and search
options, so scripts page every domain with one idiom.

Guide-star commands are their own group
---------------------------------------
The reference question -- what are we correcting on -- is asked
independently of system performance, so it lists independently.

Performance recording is a scheduling act
----------------------------------------
It belongs to the night workflow, and its permission says so.

Thin commands, thick domain
---------------------------
Bounds and rules live where tests reach them directly.

Session and performance commands are adjacent in the listing
because recording rows and declaring their session are adjacent
acts in the night workflow.
"""

from __future__ import annotations

from typing import Any

from astrovault import ao_budgets, ao_model, ao_performance, ao_sessions, ao_systems
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import vocab_ao as va

_SYSTEM_REQ = ca.req("--system", "ao_system_code")
_SYSTEM_OPT = ca.opt("--system", "ao_system_code")
_STREHL_ARGS = (
    ca.opt("--strehl-percent", "strehl_percent"),
    ca.int_arg("--strehl-bps", dest="strehl_bps"),
)
_SEEING_ARGS = (
    ca.opt("--seeing-arcsec", "seeing_arcsec"),
    ca.int_arg("--seeing-milli-arcsec", dest="seeing_milli_arcsec"),
)
_GUIDE_MAGNITUDE_ARGS = (
    ca.opt("--guide-star-magnitude", "guide_star_magnitude"),
    ca.int_arg("--guide-star-magnitude-milli", dest="guide_star_magnitude_milli"),
)
_TERM_ARGS = tuple(
    ca.int_arg(f"--{term.replace('_', '-')}-nm", required=True, dest=f"{term}_nm")
    for term in va.BUDGET_TERMS
)
_TERM_UPDATE_ARGS = tuple(
    ca.int_arg(f"--{term.replace('_', '-')}-nm", dest=f"{term}_nm") for term in va.BUDGET_TERMS
)


def _system_commands() -> tuple[cmd.Command, ...]:
    """AO system declaration, lifecycle, correction, and summary."""
    return (
        cmd.mutate(
            "create",
            "declare an adaptive-optics system on a telescope",
            ao_systems.create_ao_system,
            (
                ca.CODE,
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.NAME,
                ca.int_arg("--actuators", required=True, dest="actuators"),
                ca.choice("--wfs-kind", va.WFS_KINDS, required=True, dest="wfs_kind"),
                ca.int_arg("--loop-rate-hz", required=True, dest="loop_rate_hz"),
                ca.arg("--status", choices=va.AO_STATUSES, default="operational"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "ao system",
                "ao systems",
                ao_systems.get_ao_system,
                ao_systems.list_ao_systems,
                va.AO_STATUSES,
                ao_systems.set_ao_system_status,
                list_extra=(
                    ca.telescope_arg(required=False),
                    ca.instrument_arg(required=False),
                    ca.choice("--wfs-kind", va.WFS_KINDS, dest="wfs_kind"),
                ),
            )
        ),
        cmd.mutate(
            "update",
            "correct name, hardware figures, or instrument link",
            ao_systems.update_ao_system,
            (
                ca.CODE,
                ca.opt("--name"),
                ca.int_arg("--actuators", dest="actuators"),
                ca.choice("--wfs-kind", va.WFS_KINDS, dest="wfs_kind"),
                ca.int_arg("--loop-rate-hz", dest="loop_rate_hz"),
                ca.instrument_arg(required=False),
                ca.arg("--clear-instrument", action="store_true", dest="clear_instrument"),
                ca.opt("--notes"),
            ),
        ),
        cmd.read_command(
            "summary",
            "one AO system's site, performance aggregate, and child counts",
            ao_systems.ao_system_summary,
            (ca.CODE,),
        ),
    )


def _performance_commands() -> tuple[cmd.Command, ...]:
    """Measured performance rows: record, show, list."""
    return (
        cmd.mutate(
            "performance-record",
            "record one measured AO performance row",
            ao_performance.record_performance,
            (
                _SYSTEM_REQ,
                ca.req("--recorded-at", "recorded_at"),
                *_STREHL_ARGS,
                ca.int_arg("--residual-rms-nm", required=True, dest="residual_rms_nm"),
                *_SEEING_ARGS,
                *_GUIDE_MAGNITUDE_ARGS,
                ca.arg("--loop-closed", action="store_true", dest="loop_closed"),
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
                ca.NOTES,
            ),
            permission="scheduling",
        ),
        cmd.row_command(
            "performance-show",
            "show one AO performance row",
            ao_performance.get_performance,
            (ca.ID,),
            fields={"performance_id": "id"},
        ),
        cmd.paged_command(
            "performance-list",
            "list AO performance rows, newest first",
            ao_performance.list_performance,
            (_SYSTEM_OPT,),
        ),
    )


def _session_commands() -> tuple[cmd.Command, ...]:
    """Correction sessions: open or declare, aggregate, end, cancel."""
    return (
        cmd.mutate(
            "session-create",
            "open an AO session or declare a completed one",
            ao_sessions.create_ao_session,
            (
                ca.CODE,
                _SYSTEM_REQ,
                ca.req("--starts-at", "starts_at"),
                ca.opt("--ends-at", "ends_at"),
                ca.opt("--run", "run_code"),
                ca.opt("--guide-star", "guide_star_code"),
                ca.arg(
                    "--guide-star-kind",
                    choices=va.SESSION_GUIDE_KINDS,
                    default="none",
                    dest="guide_star_kind",
                ),
                ca.NOTES,
            ),
            permission="scheduling",
        ),
        cmd.read_command(
            "session-show",
            "show one AO session with its performance aggregate",
            ao_sessions.get_ao_session,
            (ca.CODE,),
        ),
        cmd.list_command(
            "ao sessions",
            ao_sessions.list_ao_sessions,
            name="session-list",
            extra_args=(
                _SYSTEM_OPT,
                ca.opt("--run", "run_code"),
                ca.opt("--guide-star", "guide_star_code"),
                ca.choice("--guide-star-kind", va.SESSION_GUIDE_KINDS, dest="guide_star_kind"),
            ),
        ),
        cmd.mutate(
            "session-end",
            "complete an open AO session at a stated minute",
            ao_sessions.end_ao_session,
            (ca.CODE, ca.req("--ends-at", "ends_at")),
            permission="scheduling",
        ),
        cmd.mutate(
            "session-cancel",
            "withdraw an open AO session",
            ao_sessions.cancel_ao_session,
            (ca.CODE,),
            permission="scheduling",
        ),
    )


def _budget_commands() -> tuple[cmd.Command, ...]:
    """Error budgets: declare, inspect, correct, compare to measured."""
    return (
        cmd.mutate(
            "budget-create",
            "declare an AO error budget in nanometres",
            ao_budgets.create_ao_budget,
            (ca.CODE, _SYSTEM_REQ, ca.NAME, *_TERM_ARGS, ca.NOTES),
        ),
        cmd.row_command(
            "budget-show", "show one AO error budget", ao_budgets.get_ao_budget, (ca.CODE,)
        ),
        cmd.list_command(
            "ao error budgets",
            ao_budgets.list_ao_budgets,
            name="budget-list",
            extra_args=(_SYSTEM_OPT,),
        ),
        cmd.mutate(
            "budget-status",
            "change an AO error budget status",
            ao_budgets.set_ao_budget_status,
            (ca.CODE, ca.arg("status", choices=va.BUDGET_STATUSES)),
        ),
        cmd.mutate(
            "budget-update",
            "correct an AO error budget name or terms",
            ao_budgets.update_ao_budget,
            (ca.CODE, ca.opt("--name"), *_TERM_UPDATE_ARGS, ca.opt("--notes")),
        ),
        cmd.partial_report(
            "budget-compare",
            "compare a budget total to measured residual (exit 1 while over)",
            ao_budgets.compare_ao_budget,
            (
                ca.CODE,
                ca.int_arg("--measured-nm", dest="measured_nm"),
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
            ),
            paged=False,
        ),
    )


def _calculator_commands() -> tuple[cmd.Command, ...]:
    """Maréchal prediction, required residual, fitting scaling: reads."""
    return (
        cmd.read_command(
            "predict",
            "predicted Strehl for a residual rms and wavelength",
            ao_model.predict_report,
            (
                ca.int_arg("--residual-rms-nm", dest="residual_rms_nm"),
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
            ),
        ),
        cmd.read_command(
            "required-residual",
            "largest residual rms reaching a target Strehl",
            ao_model.required_residual_report,
            (
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
                ca.opt("--target-strehl-percent", "target_strehl_percent"),
                ca.int_arg("--target-strehl-bps", dest="target_strehl_bps"),
            ),
        ),
        cmd.read_command(
            "fitting",
            "fitting error scaled between actuator counts",
            ao_model.fitting_report,
            (
                ca.int_arg("--reference-fitting-nm", dest="reference_fitting_nm"),
                ca.int_arg("--reference-actuators", dest="reference_actuators"),
                ca.int_arg("--actuators", dest="actuators"),
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
            ),
        ),
    )


def register_ao(subparsers: Any) -> None:
    """Register the ao group."""
    cg.registry_group(
        subparsers,
        "ao",
        "adaptive-optics systems, performance, sessions, and error budgets",
        *_system_commands(),
        *_performance_commands(),
        *_session_commands(),
        *_budget_commands(),
        *_calculator_commands(),
    )
