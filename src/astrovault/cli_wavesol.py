"""CLI declarations for the ``wavesol`` group: wavelength solutions.

Declarations only; domain rules live in ``wavelength_solutions``,
``wavesol_fit``, ``wavesol_apply``, and ``wavesol_drift``.
Mutations are observing-programme actions under ``scheduling``;
drift beyond tolerance is a partial answer (exit 1, full payload).
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import cli_spectroscopy_args as sa
from astrovault import vocab_spectroscopy as vs
from astrovault import wavelength_solutions as ws
from astrovault import wavesol_apply, wavesol_drift, wavesol_fit


def wavesol_group(subparsers: Any) -> None:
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
                sa.CONFIG_OPT,
                sa.LAMP_OPT,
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
                sa.CONFIG_OPT,
                sa.LAMP_OPT,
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
                list_extra=(cc.instrument_arg(required=False), sa.CONFIG_OPT),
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
            (cc.instrument_arg(), sa.CONFIG_OPT),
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
            (cc.CODE, *sa.WAVELENGTH_ARGS),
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
