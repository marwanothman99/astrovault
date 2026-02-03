"""CLI declarations for spectroscopy: ``lamp``/``wavesol``/``feature``.

Declarations only; domain rules live in ``arc_lamps``,
``lamp_lines``, ``wavelength_solutions``, ``wavesol_fit``,
``wavesol_apply``, ``wavesol_drift``, ``spectral_features``, and
``feature_analysis``. Lamp registry work needs
``registry-write`` (usage logging is observing work and needs
``scheduling``); wavelength-solution and feature mutations are
observing-programme actions under ``scheduling``. Reads need no
actor. Partial answers exit 1 with the full payload: drift
beyond tolerance, a redshift group with outliers or truncation,
and an identification list truncated at its limit.

Argument shapes mirror the exact-unit conventions: decimal
angstrom beside integer milli-angstrom, milli-pixels for fit
matches (``--match PIXEL_MILLI:WAVELENGTH_MILLI`` or
``--match PIXEL_MILLI@LINE_ID``, repeatable), nano-unit
coefficients for imported solutions, and lamp types in their
chemical capitalisation as argparse choices so ``thar`` fails
before the database opens.

Command surface notes
---------------------
The three groups mirror the operator's three questions.
Lamp commands answer "what calibration light do we have and
how much life is left in it".  Wavesol commands answer "what
polynomial turns pixels into wavelengths for this setup, and
has it moved".  Feature commands answer "what did we measure
in the spectrum and what is it".  Keeping the groups separate
keeps each help screen short enough to read at a telescope.

Partial answers follow the house rule: the full payload
prints and the exit code is one.  A drift report beyond
tolerance, a redshift group with outliers, and a truncated
identification list are all answers an operator needs to
see, not errors to hide behind a refusal.  Scripts can gate
on the exit code while humans read the same output.

Permissions split along the same seam as the rest of the
system.  Registering lamps and catalogue lines is registry
work; fitting solutions and recording features is scheduling
work, because both change what tonight's reduction will do.
Usage logging is scheduling too: it happens at the telescope,
by the person striking the lamp, not at a desk.

Flag spelling choices
---------------------
Every quantity has two spellings: a decimal flag for the
telescope and an integer milli-unit flag for scripts.  The
decimal form is what an operator reads off an atlas --
6562.819 -- and the integer form is what a pipeline emits
without floating-point formatting.  Accepting both, and
refusing a command that states both, keeps the ambiguity
where it belongs: in the open, at parse time, before the
database opens.

Match specifications are colon pairs and at-sign citations
rather than a JSON blob, because the common case is typing
five matches from a centroid list.  A script generating
hundreds of matches can still build the same strings; the
format has no escaping rules to get wrong, since both sides
are integers and the separator cannot appear inside either.

Group names are short -- lamp, wavesol, feature -- because
they are typed under time pressure, while subcommand names
stay explicit: usage-record rather than log, seed-lines
rather than seed.  The short half is the noun the operator
already knows; the explicit half is the verb whose meaning
must not be guessed.  Help text carries the units in every
flag description, since a milli-angstrom flag mistaken for
angstrom is the classic spectroscopy keystroke error.

Exit codes follow the house contract without exception in
this surface: zero for an answer, one for a partial or
negative answer with the payload printed, two for input the
system cannot use.  A drift report beyond tolerance is a
one, not a two, because the comparison succeeded and the
news is bad; conflating bad news with bad input would make
scripts unable to tell a miscalibrated spectrograph from a
misspelled flag.

Scripting against this surface
------------------------------
JSON output carries the integer milli-units beside every
decimal rendering, so a script never parses a formatted
string to recover precision.  Exit code one with a payload
is the signal to read the payload, not to retry; exit two
means the command line itself needs fixing.  Commands that
mutate require an actor, resolved the same way as the rest
of the system, and strict mode applies the permission split
without any spectroscopy-specific exceptions.  A cron job
that seeds lines nightly will report zero inserted after
the first run and exit zero, which is the correct behaviour
for an idempotent maintenance task.

Discoverability
---------------
Each group's help lists its subcommands with one-line
descriptions that state units and exit-code behaviour
where either could surprise.  The generated command
reference carries the same text, so the documentation an
operator reads offline cannot drift from the help the
binary prints.  New subcommands join the group whose noun
they act on; a command that seems to belong to two groups
usually means the domain boundary needs re-examining, not
that the command should be registered twice.
"""

from __future__ import annotations

from typing import Any

from astrovault import (
    arc_lamps,
    feature_analysis,
    lamp_lines,
    spectral_features,
    wavesol_apply,
    wavesol_drift,
    wavesol_fit,
)
from astrovault import cli_common as cc
from astrovault import vocab_spectroscopy as vs
from astrovault import wavelength_solutions as ws
from astrovault.store import Store

_TYPE = cc.choice("--type", vs.LAMP_TYPES, dest="lamp_type")
_TYPE_REQ = cc.choice("--type", vs.LAMP_TYPES, required=True, dest="lamp_type")
_WAVELENGTH = (
    cc.opt("--wavelength-angstrom", "wavelength_angstrom"),
    cc.int_arg("--wavelength-milli-angstrom", dest="wavelength_milli_angstrom"),
)
_REST = (
    cc.opt("--rest-wavelength-angstrom", "rest_wavelength_angstrom"),
    cc.int_arg("--rest-wavelength-milli-angstrom", dest="rest_wavelength_milli_angstrom"),
)
_CONFIG_OPT = cc.opt("--config", "config_code")
_LAMP_OPT = cc.opt("--lamp", "lamp_code")
_WINDOW = (
    cc.int_arg("--min-wavelength-milli-angstrom", dest="min_wavelength_milli_angstrom"),
    cc.int_arg("--max-wavelength-milli-angstrom", dest="max_wavelength_milli_angstrom"),
)
_MEASUREMENT = (
    cc.opt("--equivalent-width-angstrom", "equivalent_width_angstrom"),
    cc.int_arg(
        "--equivalent-width-milli-angstrom",
        dest="equivalent_width_milli_angstrom",
    ),
    cc.opt("--fwhm-angstrom", "fwhm_angstrom"),
    cc.int_arg("--fwhm-milli-angstrom", dest="fwhm_milli_angstrom"),
    cc.opt("--snr"),
    cc.int_arg("--snr-milli", dest="snr_milli"),
)


def _catalogue(store: Store, lamp_type: str | None = None) -> dict[str, object]:
    """Declared reference catalogue; the store is unused by design."""
    del store
    return lamp_lines.reference_catalogue(lamp_type)


def _lamp_group(subparsers: Any) -> None:
    """Lamp registry, usage log, and the line catalogue."""
    cc.registry_group(
        subparsers,
        "lamp",
        "arc calibration lamps and the lamp-line catalogue",
        cc.mutate(
            "create",
            "register an arc lamp on a spectrograph",
            arc_lamps.create_lamp,
            (
                cc.CODE,
                cc.instrument_arg(),
                _TYPE_REQ,
                cc.int_arg("--lifetime-hours", dest="lifetime_hours", required=True),
                cc.arg("--status", choices=vs.LAMP_STATUSES, default="spare"),
                cc.opt("--installed-on", "installed_on"),
                cc.int_arg("--used-minutes", dest="used_minutes", default=0),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            cc.Entity(
                "arc lamp",
                "arc lamps",
                arc_lamps.get_lamp,
                arc_lamps.list_lamps,
                vs.LAMP_STATUSES,
                arc_lamps.set_lamp_status,
                list_extra=(cc.instrument_arg(required=False), _TYPE),
            )
        ),
        cc.code_mutate(
            "update",
            "correct lifetime rating, installation date, or notes",
            arc_lamps.update_lamp,
            cc.int_arg("--lifetime-hours", dest="lifetime_hours"),
            cc.opt("--installed-on", "installed_on"),
            cc.NOTES,
        ),
        cc.code_mutate(
            "usage-record",
            "log arc minutes against an installed lamp",
            arc_lamps.record_lamp_usage,
            cc.req("--at", "used_at"),
            cc.int_arg("--minutes", required=True),
            cc.int_arg("--exposure-id", dest="exposure_id"),
            cc.NOTES,
            permission="scheduling",
        ),
        cc.paged_command(
            "usage-list",
            "list a lamp's usage log, oldest first",
            arc_lamps.list_lamp_usage,
            (cc.CODE,),
        ),
        cc.mutate(
            "line-add",
            "add a custom catalogue line",
            lamp_lines.add_lamp_line,
            (
                _TYPE_REQ,
                *_WAVELENGTH,
                cc.int_arg("--intensity", dest="relative_intensity", default=1000),
                cc.req("--species"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "line-show",
            "show one catalogue line",
            lamp_lines.get_lamp_line,
            (cc.ID,),
            fields={"line_id": "id"},
        ),
        cc.paged_command(
            "line-list",
            "list catalogue lines in wavelength order",
            lamp_lines.list_lamp_lines,
            (
                _TYPE,
                cc.choice("--source", vs.LAMP_LINE_SOURCES),
                cc.opt("--species"),
                *_WINDOW,
            ),
        ),
        cc.mutate(
            "line-update",
            "correct a custom catalogue line",
            lamp_lines.update_lamp_line,
            (
                cc.ID,
                *_WAVELENGTH,
                cc.int_arg("--intensity", dest="relative_intensity"),
                cc.opt("--species"),
                cc.NOTES,
            ),
            fields={"line_id": "id"},
        ),
        cc.mutate(
            "line-delete",
            "delete a custom catalogue line no fit cites",
            lamp_lines.delete_lamp_line,
            (cc.ID,),
            fields={"line_id": "id"},
        ),
        cc.mutate_report(
            "seed-lines",
            "seed declared reference lines (idempotent)",
            lamp_lines.seed_reference_lines,
            (_TYPE,),
        ),
        cc.read_command(
            "catalogue",
            "show the declared reference line catalogue",
            _catalogue,
            (_TYPE,),
        ),
    )


def _wavesol_group(subparsers: Any) -> None:
    """Solution registry, fitting, activation, apply/inverse, drift."""
    cc.scheduling_group(
        subparsers,
        "wavesol",
        "wavelength solutions: fit, activate, apply, drift",
        cc.mutate(
            "create",
            "record an imported wavelength solution as a draft",
            ws.create_solution,
            (
                cc.CODE,
                cc.instrument_arg(),
                _CONFIG_OPT,
                _LAMP_OPT,
                cc.int_arg("--degree", required=True),
                cc.int_arg("--coeff0-nano", dest="coeff0_nano", required=True),
                cc.int_arg("--coeff1-nano", dest="coeff1_nano", default=0),
                cc.int_arg("--coeff2-nano", dest="coeff2_nano", default=0),
                cc.int_arg("--coeff3-nano", dest="coeff3_nano", default=0),
                cc.int_arg("--pixel-min-milli", dest="pixel_min_milli", required=True),
                cc.int_arg("--pixel-max-milli", dest="pixel_max_milli", required=True),
                cc.int_arg("--rms-milli-angstrom", dest="rms_milli_angstrom", default=0),
                cc.int_arg(
                    "--max-residual-milli-angstrom",
                    dest="max_residual_milli_angstrom",
                    default=0,
                ),
                cc.int_arg("--line-count", dest="line_count", default=0),
                cc.NOTES,
            ),
        ),
        cc.mutate(
            "fit",
            "fit a draft solution from pixel/wavelength matches",
            wavesol_fit.fit_solution,
            (
                cc.CODE,
                cc.instrument_arg(),
                _CONFIG_OPT,
                _LAMP_OPT,
                cc.int_arg("--degree", default=2),
                cc.arg("--match", action="append", required=True, dest="matches"),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            cc.Entity(
                "wavelength solution",
                "wavelength solutions",
                ws.get_solution,
                ws.list_solutions,
                vs.SOLUTION_STATUSES,
                ws.set_solution_status,
                list_extra=(cc.instrument_arg(required=False), _CONFIG_OPT),
            )
        ),
        cc.code_mutate(
            "update",
            "amend solution notes (coefficients are immutable)",
            ws.update_solution,
            cc.NOTES,
        ),
        cc.code_mutate(
            "activate",
            "activate a solution, superseding the incumbent",
            ws.activate_solution,
        ),
        cc.row_command(
            "active",
            "show the active solution for an instrument/configuration",
            ws.active_solution,
            (cc.instrument_arg(), _CONFIG_OPT),
        ),
        cc.read_command(
            "apply",
            "wavelength at a pixel position",
            wavesol_apply.apply_solution,
            (
                cc.CODE,
                cc.opt("--pixel"),
                cc.int_arg("--pixel-milli", dest="pixel_milli"),
                cc.arg(
                    "--allow-extrapolation",
                    action="store_true",
                    dest="allow_extrapolation",
                ),
            ),
        ),
        cc.read_command(
            "inverse",
            "pixel position of a wavelength",
            wavesol_apply.inverse_solution,
            (cc.CODE, *_WAVELENGTH),
        ),
        cc.paged_command(
            "matches",
            "list a solution's fit matches with residuals",
            wavesol_fit.list_solution_matches,
            (cc.CODE,),
        ),
        cc.partial_report(
            "drift",
            "shift against the active solution (exit 1 beyond tolerance)",
            wavesol_drift.solution_drift,
            (
                cc.CODE,
                cc.opt("--against", "against_code"),
                cc.arg(
                    "--pixel-milli",
                    action="append",
                    type=int,
                    default=None,
                    dest="reference_pixels_milli",
                ),
                cc.int_arg(
                    "--tolerance-milli-angstrom",
                    dest="tolerance_milli_angstrom",
                    default=vs.DEFAULT_DRIFT_TOLERANCE_MILLI_ANGSTROM,
                ),
            ),
            paged=False,
        ),
    )


def _feature_group(subparsers: Any) -> None:
    """Feature registry plus identification/redshift/Doppler analysis."""
    cc.scheduling_group(
        subparsers,
        "feature",
        "spectral features, identification, redshift, Doppler velocity",
        cc.mutate(
            "record",
            "record a measured spectral feature",
            spectral_features.record_feature,
            (
                cc.target_arg(required=False),
                cc.opt("--product", "product_code"),
                cc.instrument_arg(required=False),
                cc.opt("--at", "observed_at"),
                *_WAVELENGTH,
                *_REST,
                cc.choice("--kind", vs.FEATURE_KINDS, required=True),
                cc.text_arg("--element"),
                *_MEASUREMENT,
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one spectral feature",
            spectral_features.get_feature,
            (cc.ID,),
            fields={"feature_id": "id"},
        ),
        cc.paged_command(
            "list",
            "list spectral features in wavelength order",
            spectral_features.list_features,
            (
                cc.target_arg(required=False),
                cc.opt("--product", "product_code"),
                cc.instrument_arg(required=False),
                cc.choice("--kind", vs.FEATURE_KINDS),
                cc.opt("--element"),
                *_WINDOW,
            ),
        ),
        cc.mutate(
            "update",
            "correct a feature measurement (provenance is fixed)",
            spectral_features.update_feature,
            (
                cc.ID,
                *_WAVELENGTH,
                *_REST,
                cc.arg(
                    "--clear-rest-wavelength",
                    action="store_true",
                    dest="clear_rest_wavelength",
                ),
                cc.choice("--kind", vs.FEATURE_KINDS),
                cc.opt("--element"),
                *_MEASUREMENT,
                cc.NOTES,
            ),
            fields={"feature_id": "id"},
        ),
        cc.mutate(
            "delete",
            "delete a feature recorded in error",
            spectral_features.delete_feature,
            (cc.ID,),
            fields={"feature_id": "id"},
        ),
        cc.read_command(
            "identify",
            "rank catalogue candidates for an observed wavelength",
            feature_analysis.identify_feature,
            (
                cc.int_arg("--feature-id", dest="feature_id"),
                *_WAVELENGTH,
                cc.int_arg(
                    "--tolerance-milli-angstrom",
                    dest="tolerance_milli_angstrom",
                    default=vs.DEFAULT_IDENTIFY_TOLERANCE_MILLI_ANGSTROM,
                ),
                _TYPE,
                cc.int_arg("--assumed-redshift-micro", dest="assumed_redshift_micro", default=0),
                cc.int_arg("--limit", default=vs.DEFAULT_IDENTIFY_LIMIT),
            ),
            exit_code=cc.exit_if("truncated"),
        ),
        cc.partial_report(
            "redshift",
            "median redshift of a feature group (exit 1 on outliers)",
            feature_analysis.redshift_estimate,
            (
                cc.arg(
                    "--feature-id",
                    action="append",
                    type=int,
                    default=None,
                    dest="feature_ids",
                ),
                cc.target_arg(required=False),
                cc.opt("--product", "product_code"),
                cc.int_arg(
                    "--tolerance-micro",
                    dest="tolerance_micro",
                    default=vs.DEFAULT_REDSHIFT_TOLERANCE_MICRO,
                ),
            ),
            paged=False,
        ),
        cc.read_command(
            "doppler",
            "Doppler velocity of a feature against its rest wavelength",
            feature_analysis.doppler_feature,
            (cc.ID, *_REST),
            fields={"feature_id": "id"},
        ),
        cc.mutate_report(
            "record-rv",
            "record a feature's Doppler velocity into the RV series",
            feature_analysis.record_feature_rv,
            (
                cc.ID,
                cc.opt("--uncertainty-m-s", "uncertainty_m_s"),
                cc.int_arg("--uncertainty-milli-m-s", dest="uncertainty_milli_m_s"),
                cc.opt("--at", "observed_at"),
                cc.instrument_arg(required=False),
                cc.opt("--candidate", "candidate_code"),
                cc.int_arg("--exposure-id", dest="exposure_id"),
                cc.NOTES,
            ),
            fields={"feature_id": "id"},
        ),
    )


def register_spectroscopy(subparsers: Any) -> None:
    """Register the three spectroscopy command groups.

    Order is lamp, wavesol, feature: the calibration hardware,
    the solution fitted from it, then the science lines measured
    under that solution.
    """
    _lamp_group(subparsers)
    _wavesol_group(subparsers)
    _feature_group(subparsers)
