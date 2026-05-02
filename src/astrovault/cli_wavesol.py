"""CLI declarations for the ``wavesol`` group: wavelength solutions.

Declarations only; domain rules live in ``wavelength_solutions``,
``wavesol_fit``, ``wavesol_apply``, and ``wavesol_drift``.
Mutations are observing-programme actions under ``scheduling``;
drift beyond tolerance is a partial answer (exit 1, full payload).

Solutions are derived, and the CLI says so
-----------------------------------------
A wavelength solution is computed from matched arc lines, not
typed in, and the command shape reflects that: the operator
supplies the frame, the lamp, and the matching tolerances, and
the domain returns the fitted polynomial with its residuals.
There is deliberately no command to edit a solution's
coefficients. A solution that is wrong is superseded by a new
fit from corrected matches, leaving the old one readable, so a
spectrum reduced last month can still be traced to the exact
solution that reduced it.

Partial answers
---------------
A fit that matches too few lines, or whose residuals exceed the
declared bound, is a partial answer: the payload reports what
was matched and why the fit was refused, and the exit code is
1. Scripts driving nightly calibration depend on that
distinction -- exit 0 means a solution exists and may be
applied, exit 1 means a human should look at the arc frame,
and exit 2 means the invocation itself was wrong.

Residuals are the answer's credentials
-------------------------------------
A wavelength solution without residuals is an assertion; with
them, it is evidence. The commands surface fit quality in
every payload so a solution is never applied on faith, and a
degrading lamp announces itself in rising residuals before it
ruins a night.

Supersede, never edit
---------------------
A better fit supersedes a solution; it does not edit it. Two
reductions of the same spectrum under two solutions can then
be compared honestly, and the question "which solution made
this spectrum" always has an answer.

Matching tolerances are stated
-----------------------------
The tolerance within which an observed line matches a catalogue
line is an argument with a declared default, echoed in the
payload. A solution fitted with a loose tolerance is a
different claim from one fitted tight, and the record says
which was made.

Solutions name their lamp and frame
----------------------------------
Every solution records the lamp, the arc frame, and the
tolerances it was fitted with. Provenance is complete enough
to refit the solution from stored inputs and get the same
coefficients, which is the reproducibility bar for calibration.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_spectroscopy_args as sa
from astrovault import vocab_spectroscopy as vs
from astrovault import wavelength_solutions as ws
from astrovault import wavesol_apply, wavesol_drift, wavesol_fit


def wavesol_group(subparsers: Any) -> None:
    """Solution registry, fitting, activation, apply/inverse, drift."""
    cg.scheduling_group(
        subparsers,
        "wavesol",
        "wavelength solutions: fit, activate, apply, drift",
        cmd.mutate(
            "create",
            "record an imported wavelength solution as a draft",
            ws.create_solution,
            (
                ca.CODE,
                ca.instrument_arg(),
                sa.CONFIG_OPT,
                sa.LAMP_OPT,
                ca.int_arg("--degree", required=True),
                ca.int_arg("--coeff0-nano", dest="coeff0_nano", required=True),
                ca.int_arg("--coeff1-nano", dest="coeff1_nano", default=0),
                ca.int_arg("--coeff2-nano", dest="coeff2_nano", default=0),
                ca.int_arg("--coeff3-nano", dest="coeff3_nano", default=0),
                ca.int_arg("--pixel-min-milli", dest="pixel_min_milli", required=True),
                ca.int_arg("--pixel-max-milli", dest="pixel_max_milli", required=True),
                ca.int_arg("--rms-milli-angstrom", dest="rms_milli_angstrom", default=0),
                ca.int_arg(
                    "--max-residual-milli-angstrom",
                    dest="max_residual_milli_angstrom",
                    default=0,
                ),
                ca.int_arg("--line-count", dest="line_count", default=0),
                ca.NOTES,
            ),
        ),
        cmd.mutate(
            "fit",
            "fit a draft solution from pixel/wavelength matches",
            wavesol_fit.fit_solution,
            (
                ca.CODE,
                ca.instrument_arg(),
                sa.CONFIG_OPT,
                sa.LAMP_OPT,
                ca.int_arg("--degree", default=2),
                ca.arg("--match", action="append", required=True, dest="matches"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "wavelength solution",
                "wavelength solutions",
                ws.get_solution,
                ws.list_solutions,
                vs.SOLUTION_STATUSES,
                ws.set_solution_status,
                list_extra=(ca.instrument_arg(required=False), sa.CONFIG_OPT),
            )
        ),
        cmd.code_mutate(
            "update",
            "amend solution notes (coefficients are immutable)",
            ws.update_solution,
            ca.NOTES,
        ),
        cmd.code_mutate(
            "activate",
            "activate a solution, superseding the incumbent",
            ws.activate_solution,
        ),
        cmd.row_command(
            "active",
            "show the active solution for an instrument/configuration",
            ws.active_solution,
            (ca.instrument_arg(), sa.CONFIG_OPT),
        ),
        cmd.read_command(
            "apply",
            "wavelength at a pixel position",
            wavesol_apply.apply_solution,
            (
                ca.CODE,
                ca.opt("--pixel"),
                ca.int_arg("--pixel-milli", dest="pixel_milli"),
                ca.arg(
                    "--allow-extrapolation",
                    action="store_true",
                    dest="allow_extrapolation",
                ),
            ),
        ),
        cmd.read_command(
            "inverse",
            "pixel position of a wavelength",
            wavesol_apply.inverse_solution,
            (ca.CODE, *sa.WAVELENGTH_ARGS),
        ),
        cmd.paged_command(
            "matches",
            "list a solution's fit matches with residuals",
            wavesol_fit.list_solution_matches,
            (ca.CODE,),
        ),
        cmd.partial_report(
            "drift",
            "shift against the active solution (exit 1 beyond tolerance)",
            wavesol_drift.solution_drift,
            (
                ca.CODE,
                ca.opt("--against", "against_code"),
                ca.arg(
                    "--pixel-milli",
                    action="append",
                    type=int,
                    default=None,
                    dest="reference_pixels_milli",
                ),
                ca.int_arg(
                    "--tolerance-milli-angstrom",
                    dest="tolerance_milli_angstrom",
                    default=vs.DEFAULT_DRIFT_TOLERANCE_MILLI_ANGSTROM,
                ),
            ),
            paged=False,
        ),
    )
