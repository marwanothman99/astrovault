"""CLI surface for pointing models, focus records, and detectors.

Declarations only. Partial answers exit 1 with the full payload: a
pointing report whose RMS exceeds the acceptance threshold (or has no
observations), and a detector evaluation that fails its criteria.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import detector, detector_reports, focus, pointing, pointing_reports
from astrovault import pointing_observations as observations
from astrovault.vocab_registry import EXPOSURE_FILTERS

_CRITERIA_FLAGS = (
    "max_read_noise_milli",
    "max_dark_current_micro",
    "max_linearity_bps",
    "max_bad_pixel_bps",
    "min_full_well_electrons",
)


def _criteria(args: argparse.Namespace) -> detector.AcceptanceCriteria:
    defaults = detector.AcceptanceCriteria()
    return detector.AcceptanceCriteria(
        **{
            flag: getattr(args, flag)
            if getattr(args, flag) is not None
            else getattr(defaults, flag)
            for flag in _CRITERIA_FLAGS
        }
    )


_CRITERIA_ARGS = tuple(
    ca.int_arg(f"--{flag.replace('_', '-')}", dest=flag) for flag in _CRITERIA_FLAGS
)


def _pointing(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "pointing",
        "pointing models and test observations",
        cmd.mutate(
            "create",
            "create a draft pointing model version for a telescope",
            pointing.create_model,
            (
                ca.CODE,
                ca.telescope_arg(),
                ca.int_arg("--version"),
                ca.opt("--azimuth-offset", "azimuth_offset"),
                ca.opt("--altitude-offset", "altitude_offset"),
                ca.opt("--collimation"),
                ca.opt("--flexure-sin", "flexure_sin"),
                ca.opt("--flexure-cos", "flexure_cos"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("pointing model", pointing.get_model),
        cmd.list_command(
            "pointing models",
            pointing.list_models,
            extra_args=(ca.telescope_arg(required=False),),
        ),
        cmd.mutate(
            "activate",
            "activate a model, superseding the telescope's incumbent",
            pointing.activate_model,
            (ca.CODE,),
        ),
        cmd.mutate(
            "supersede",
            "retire a draft/active model without a replacement",
            pointing.supersede_model,
            (ca.CODE,),
        ),
        cmd.row_command(
            "active",
            "show a telescope's active pointing model",
            pointing.active_model,
            (ca.telescope_arg(),),
            fields={"telescope_code": "telescope_code"},
        ),
        cmd.mutate(
            "observe",
            "record a commanded vs measured pointing observation",
            observations.record_observation,
            (
                ca.req("--model", "model_code"),
                ca.req("--recorded-at", "recorded_at"),
                ca.req("--commanded-alt", "commanded_alt"),
                ca.req("--commanded-az", "commanded_az"),
                ca.req("--measured-alt", "measured_alt"),
                ca.req("--measured-az", "measured_az"),
                ca.opt("--target", "target_code"),
            ),
        ),
        cmd.paged_command(
            "observations",
            "list pointing observations",
            observations.list_observations,
            (ca.opt("--model", "model_code"), ca.opt("--target", "target_code")),
        ),
        cmd.read_command(
            "report",
            "RMS residual vs acceptance threshold (exit 1 unless accepted)",
            pointing_reports.pointing_report,
            (
                ca.req("--model", "model_code"),
                ca.int_arg(
                    "--acceptance-rms-milli-arcsec",
                    dest="acceptance_rms_milli_arcsec",
                    default=5000,
                ),
            ),
            exit_code=cmd.exit_unless("accepted"),
        ),
    )


def _focus(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "focus",
        "focus records and temperature regression",
        cmd.mutate(
            "record",
            "record one focus measurement",
            focus.record_focus,
            (
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.req("--recorded-at", "recorded_at"),
                ca.req("--temperature-c", "temperature_c"),
                ca.int_arg("--focus-position", required=True, dest="focus_position"),
                ca.req("--fwhm-arcsec", "fwhm_arcsec"),
                ca.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
            ),
        ),
        cmd.paged_command(
            "list",
            "list focus records, newest first",
            focus.list_focus_records,
            (
                ca.telescope_arg(required=False),
                ca.instrument_arg(required=False),
                ca.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
            ),
        ),
        cmd.read_command(
            "regression",
            "focus-temperature regression, outliers, and prediction",
            focus.regression_report,
            (
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
                ca.opt("--from", "from_date"),
                ca.opt("--to", "to_date"),
                ca.opt("--predict-temperature-c", "predict_temperature_c"),
                ca.arg("--sigma-k", default="3", dest="sigma_k"),
            ),
        ),
    )


def _detector(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "detector",
        "detector characterisation and exposure SNR",
        cmd.mutate(
            "create",
            "record a draft detector characterisation",
            detector.create_characterisation,
            (
                ca.CODE,
                ca.instrument_arg(),
                ca.req("--measured-on", "measured_on"),
                ca.req("--gain"),
                ca.req("--read-noise", "read_noise"),
                ca.req("--dark-current", "dark_current"),
                ca.int_arg("--full-well-electrons", required=True, dest="full_well_electrons"),
                ca.int_arg(
                    "--linearity-deviation-bps",
                    required=True,
                    dest="linearity_deviation_bps",
                ),
                ca.int_arg("--bad-pixel-count", required=True, dest="bad_pixel_count"),
                ca.int_arg("--total-pixel-count", dest="total_pixel_count"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("detector characterisation", detector.get_characterisation),
        cmd.list_command(
            "detector characterisations",
            detector.list_characterisations,
            extra_args=(ca.instrument_arg(required=False),),
        ),
        cmd.read_command(
            "evaluate",
            "evaluate acceptance criteria (exit 1 unless passing)",
            detector_reports.evaluate_characterisation,
            (ca.CODE, *_CRITERIA_ARGS),
            omit=_CRITERIA_FLAGS,
            derived={"criteria": _criteria},
            exit_code=cmd.exit_unless("passed"),
        ),
        cmd.mutate(
            "accept",
            "accept a draft that passes the acceptance criteria",
            detector_reports.accept_characterisation,
            (ca.CODE, *_CRITERIA_ARGS),
            omit=_CRITERIA_FLAGS,
            derived={"criteria": _criteria},
        ),
        cmd.read_command(
            "drift",
            "drift vs the previous accepted characterisation (bps)",
            detector_reports.drift_report,
            (ca.CODE,),
        ),
        cmd.read_command(
            "snr",
            "exposure SNR from this detector's noise figures",
            detector_reports.snr_for_characterisation,
            (
                ca.CODE,
                ca.req("--magnitude"),
                ca.req("--exposure-seconds", "exposure_seconds"),
                ca.int_arg("--throughput-bps", dest="throughput_bps", default=5000),
                ca.int_arg("--reference-flux-e-per-s", dest="reference_flux_e_per_s"),
                ca.arg(
                    "--sky-e-per-s-per-pixel",
                    default="0",
                    dest="sky_e_per_s_per_pixel",
                ),
                ca.int_arg("--aperture-pixels", dest="aperture_pixels", default=1),
            ),
        ),
    )


def register_engineering(subparsers: Any) -> None:
    _pointing(subparsers)
    _focus(subparsers)
    _detector(subparsers)
