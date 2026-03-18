"""CLI declarations for spectroscopy: ``lamp``/``wavesol``/``feature``.

The three groups mirror the operator's three questions and live
at their seams in ``cli_lamps``, ``cli_wavesol``, and
``cli_features``, composing the shared argument shapes in
``cli_spectroscopy_args``. This module only registers them, in
calibration order: the hardware, the solution fitted from it,
then the science lines measured under that solution. Partial
answers exit 1 with the full payload: drift beyond tolerance, a
redshift group with outliers or truncation, and an identification
list truncated at its limit.

Why three modules behind one registration
-----------------------------------------
Spectroscopy grew three distinct operator workflows -- the lamp
catalogue, wavelength solutions, and spectral features -- each
with its own permission reasoning and partial-exit behaviour.
They register through this one entry point so the top-level CLI
lists a single spectroscopy area, while each workflow's
declarations live in a module small enough to review whole.
The split is at the workflow seam, not at an arbitrary line
count: a change to lamp catalogue flags touches the lamp
module and its tests, and cannot accidentally alter a feature
command's dests. Shared flag shapes live in the arguments
module both sides import, which is the declared contract
between the three.

Registration order inside the group follows the calibration
workflow -- lamps first, because a solution needs a lamp;
solutions next, because features are measured on calibrated
spectra; features last -- so the help text teaches the
dependency order to a new operator.

One area, three workflows
-------------------------
The registration entry point is deliberately trivial: it calls
the three group registrars in workflow order and does nothing
else. Logic here would be a fourth workflow hiding inside the
wiring; the triviality is what makes the wiring auditable at a
glance.

Order teaches dependency
-----------------------
Lamps, solutions, features: the registration order is the
order in which each workflow's output feeds the next. Help
text that teaches dependency order prevents the new-operator
error of measuring features on an uncalibrated spectrum.

Trivial wiring, reviewed workflows
---------------------------------
This module's triviality is intentional and reviewed: three
registrars, workflow order, nothing else. The substance is in
the three modules it wires, each small enough to hold in mind
while reviewing a change to it.

The three registrars are imported, not discovered
--------------------------------------------------
Registration is explicit imports in workflow order, never
plugin discovery or import-time side effects. What commands
exist is therefore readable from the wiring, and a missing
group is a missing line, not a loader configuration.
"""

from __future__ import annotations

from typing import Any

from astrovault.cli_features import feature_group
from astrovault.cli_lamps import lamp_group
from astrovault.cli_wavesol import wavesol_group


def register_spectroscopy(subparsers: Any) -> None:
    """Register the three spectroscopy command groups."""
    lamp_group(subparsers)
    wavesol_group(subparsers)
    feature_group(subparsers)
