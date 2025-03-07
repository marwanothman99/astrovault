"""CLI surface for pointing models, focus records, and detectors.

Declarations only. Partial answers exit 1 with the full payload: a
pointing report whose RMS exceeds the acceptance threshold (or has no
observations), and a detector evaluation that fails its criteria.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import cli_common as cc
from astrovault import detector, detector_reports, focus, pointing, pointing_reports
from astrovault import pointing_observations as observations
from astrovault.declarations_registry import EXPOSURE_FILTERS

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
    cc.int_arg(f"--{flag.replace('_', '-')}", dest=flag) for flag in _CRITERIA_FLAGS
)


def _pointing(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "pointing",
        "pointing models and test observations",
        cc.mutate(
            "create",
            "create a draft pointing model version for a telescope",
            pointing.create_model,
            (
                cc.CODE,
                cc.telescope_arg(),
                cc.int_arg("--version"),
                cc.opt("--azimuth-offset", "azimuth_offset"),
                cc.opt("--altitude-offset", "altitude_offset"),
                cc.opt("--collimation"),
                cc.opt("--flexure-sin", "flexure_sin"),
                cc.opt("--flexure-cos", "flexure_cos"),
                cc.NOTES,
            ),
        ),
        cc.show_command("pointing model", pointing.get_model),
        cc.list_command(
            "pointing models",
            pointing.list_models,
            extra_args=(cc.telescope_arg(required=False),),
        ),
        cc.mutate(
            "activate",
            "activate a model, superseding the telescope's incumbent",
            pointing.activate_model,
            (cc.CODE,),
        ),
        cc.mutate(
            "supersede",
            "retire a draft/active model without a replacement",
            pointing.supersede_model,
            (cc.CODE,),
        ),
        cc.row_command(
            "active",
            "show a telescope's active pointing model",
            pointing.active_model,
            (cc.telescope_arg(),),
            fields={"telescope_code": "telescope_code"},
        ),
        cc.mutate(
            "observe",
            "record a commanded vs measured pointing observation",
            observations.record_observation,
            (
                cc.req("--model", "model_code"),
                cc.req("--recorded-at", "recorded_at"),
                cc.req("--commanded-alt", "commanded_alt"),
                cc.req("--commanded-az", "commanded_az"),
                cc.req("--measured-alt", "measured_alt"),
                cc.req("--measured-az", "measured_az"),
                cc.opt("--target", "target_code"),
            ),
        ),
        cc.paged_command(
            "observations",
            "list pointing observations",
            observations.list_observations,
            (cc.opt("--model", "model_code"), cc.opt("--target", "target_code")),
        ),
        cc.read_command(
            "report",
            "RMS residual vs acceptance threshold (exit 1 unless accepted)",
            pointing_reports.pointing_report,
            (
                cc.req("--model", "model_code"),
                cc.int_arg(
                    "--acceptance-rms-milli-arcsec",
                    dest="acceptance_rms_milli_arcsec",
                    default=5000,
                ),
            ),
            exit_code=cc.exit_unless("accepted"),
        ),
    )


def _focus(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "focus",
        "focus records and temperature regression",
        cc.mutate(
            "record",
            "record one focus measurement",
            focus.record_focus,
            (
                cc.telescope_arg(),
                cc.instrument_arg(required=False),
                cc.req("--recorded-at", "recorded_at"),
                cc.req("--temperature-c", "temperature_c"),
                cc.int_arg("--focus-position", required=True, dest="focus_position"),
                cc.req("--fwhm-arcsec", "fwhm_arcsec"),
                cc.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
            ),
        ),
        cc.paged_command(
            "list",
            "list focus records, newest first",
            focus.list_focus_records,
            (
                cc.telescope_arg(required=False),
                cc.instrument_arg(required=False),
                cc.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
            ),
        ),
        cc.read_command(
            "regression",
            "focus-temperature regression, outliers, and prediction",
            focus.regression_report,
            (
                cc.telescope_arg(),
                cc.instrument_arg(required=False),
                cc.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
                cc.opt("--from", "from_date"),
                cc.opt("--to", "to_date"),
                cc.opt("--predict-temperature-c", "predict_temperature_c"),
                cc.arg("--sigma-k", default="3", dest="sigma_k"),
            ),
        ),
    )


def _detector(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "detector",
        "detector characterisation and exposure SNR",
        cc.mutate(
            "create",
            "record a draft detector characterisation",
            detector.create_characterisation,
            (
                cc.CODE,
                cc.instrument_arg(),
                cc.req("--measured-on", "measured_on"),
                cc.req("--gain"),
                cc.req("--read-noise", "read_noise"),
                cc.req("--dark-current", "dark_current"),
                cc.int_arg("--full-well-electrons", required=True, dest="full_well_electrons"),
                cc.int_arg(
                    "--linearity-deviation-bps",
                    required=True,
                    dest="linearity_deviation_bps",
                ),
                cc.int_arg("--bad-pixel-count", required=True, dest="bad_pixel_count"),
                cc.int_arg("--total-pixel-count", dest="total_pixel_count"),
                cc.NOTES,
            ),
        ),
        cc.show_command("detector characterisation", detector.get_characterisation),
        cc.list_command(
            "detector characterisations",
            detector.list_characterisations,
            extra_args=(cc.instrument_arg(required=False),),
        ),
        cc.read_command(
            "evaluate",
            "evaluate acceptance criteria (exit 1 unless passing)",
            detector_reports.evaluate_characterisation,
            (cc.CODE, *_CRITERIA_ARGS),
            omit=_CRITERIA_FLAGS,
            derived={"criteria": _criteria},
            exit_code=cc.exit_unless("passed"),
        ),
        cc.mutate(
            "accept",
            "accept a draft that passes the acceptance criteria",
            detector_reports.accept_characterisation,
            (cc.CODE, *_CRITERIA_ARGS),
            omit=_CRITERIA_FLAGS,
            derived={"criteria": _criteria},
        ),
        cc.read_command(
            "drift",
            "drift vs the previous accepted characterisation (bps)",
            detector_reports.drift_report,
            (cc.CODE,),
        ),
        cc.read_command(
            "snr",
            "exposure SNR from this detector's noise figures",
            detector_reports.snr_for_characterisation,
            (
                cc.CODE,
                cc.req("--magnitude"),
                cc.req("--exposure-seconds", "exposure_seconds"),
                cc.int_arg("--throughput-bps", dest="throughput_bps", default=5000),
                cc.int_arg("--reference-flux-e-per-s", dest="reference_flux_e_per_s"),
                cc.arg(
                    "--sky-e-per-s-per-pixel",
                    default="0",
                    dest="sky_e_per_s_per_pixel",
                ),
                cc.int_arg("--aperture-pixels", dest="aperture_pixels", default=1),
            ),
        ),
    )


def register_engineering(subparsers: Any) -> None:
    _pointing(subparsers)
    _focus(subparsers)
    _detector(subparsers)
