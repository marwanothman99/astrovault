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
"""

from __future__ import annotations

from typing import Any

from astrovault import arc_lamps, feature_analysis, lamp_lines, spectral_features
from astrovault import cli_common as cc
from astrovault import vocab_spectroscopy as vs
from astrovault import wavesol_apply, wavesol_drift, wavesol_fit
from astrovault.store import Store
from astrovault.wavelength_solutions import (
    activate_solution,
    active_solution,
    create_solution,
    get_solution,
    list_solutions,
    set_solution_status,
    update_solution,
)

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
                cc.int_arg("--min-wavelength-milli-angstrom", dest="min_wavelength_milli_angstrom"),
                cc.int_arg("--max-wavelength-milli-angstrom", dest="max_wavelength_milli_angstrom"),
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
            create_solution,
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
                get_solution,
                list_solutions,
                vs.SOLUTION_STATUSES,
                set_solution_status,
                list_extra=(cc.instrument_arg(required=False), _CONFIG_OPT),
            )
        ),
        cc.code_mutate(
            "update",
            "amend solution notes (coefficients are immutable)",
            update_solution,
            cc.NOTES,
        ),
        cc.code_mutate(
            "activate",
            "activate a solution, superseding the incumbent",
            activate_solution,
        ),
        cc.row_command(
            "active",
            "show the active solution for an instrument/configuration",
            active_solution,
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
                cc.opt("--equivalent-width-angstrom", "equivalent_width_angstrom"),
                cc.int_arg(
                    "--equivalent-width-milli-angstrom",
                    dest="equivalent_width_milli_angstrom",
                ),
                cc.opt("--fwhm-angstrom", "fwhm_angstrom"),
                cc.int_arg("--fwhm-milli-angstrom", dest="fwhm_milli_angstrom"),
                cc.opt("--snr"),
                cc.int_arg("--snr-milli", dest="snr_milli"),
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
                cc.int_arg("--min-wavelength-milli-angstrom", dest="min_wavelength_milli_angstrom"),
                cc.int_arg("--max-wavelength-milli-angstrom", dest="max_wavelength_milli_angstrom"),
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
                cc.opt("--equivalent-width-angstrom", "equivalent_width_angstrom"),
                cc.int_arg(
                    "--equivalent-width-milli-angstrom",
                    dest="equivalent_width_milli_angstrom",
                ),
                cc.opt("--fwhm-angstrom", "fwhm_angstrom"),
                cc.int_arg("--fwhm-milli-angstrom", dest="fwhm_milli_angstrom"),
                cc.opt("--snr"),
                cc.int_arg("--snr-milli", dest="snr_milli"),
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
