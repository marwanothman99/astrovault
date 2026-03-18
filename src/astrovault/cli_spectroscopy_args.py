"""Shared spectroscopy CLI argument shapes.

Decimal angstrom beside integer milli-angstrom, milli-pixels for
fit matches, nano-unit coefficients for imported solutions, and
lamp types in their chemical capitalisation as argparse choices
so ``thar`` fails before the database opens. Declared once here;
the lamp, wavesol, and feature group modules compose them.

Shared spectroscopy flag shapes
------------------------------
Lamp, wavelength-solution, and feature commands share argument
shapes -- wavelength pairs, lamp kinds, solution references --
declared once here so the three groups cannot drift in dests or
defaults. The split of the spectroscopy CLI into lamp, wavesol,
and feature modules made this sharing explicit: what was
implicitly common inside one large module is now a declared
contract between three small ones, which is the honest shape of
the dependency.

Exact wavelengths
-----------------
Wavelengths arrive as decimal angstrom or integer
milli-angstrom pairs, converted by the domain with its bounds,
never by argparse into a float. A line centre known to a
milli-angstrom must survive the CLI intact, or every velocity
derived from it inherits the rounding.

One spelling per quantity
-------------------------
Wavelength, lamp-kind, and solution-reference flags are
spelled here once for the lamp, wavesol, and feature groups.
The alternative -- each group spelling its own -- drifts in
dest names first and defaults second, and the drift surfaces
as a handler receiving a keyword it does not declare, in
production, on the command nobody tested that week. Shared
declarations make that class of error unrepresentable: the
dest is part of the declaration every group composes.

Defaults match the domain's
--------------------------
Where a flag has a default, it is the domain's declared
default, imported rather than restated. A CLI default that
drifted from the domain's would make the same request mean
different things depending on the surface it arrived through.

Solution references are ids, stated
----------------------------------
Commands that apply or inspect a wavelength solution name it
by id, because solutions are derived artefacts with versions,
not named entities with codes. The argument declaration makes
that distinction visible in the help.

Shared shapes, separate workflows
---------------------------------
Sharing argument declarations does not merge the workflows;
it only guarantees they spell shared quantities identically.
The lamp catalogue, the solution fit, and the feature record
remain separate commands with separate permissions and rules.

Tolerances are arguments, not constants
---------------------------------------
Matching tolerance and similar judgement quantities are flags
with declared defaults, echoed in payloads, because the right
value depends on the instrument and the night. A constant
buried in code would make that judgement invisible.
"""

from __future__ import annotations

from astrovault import cli_common as cc
from astrovault import vocab_spectroscopy as vs

TYPE_ARG = cc.choice("--type", vs.LAMP_TYPES, dest="lamp_type")
TYPE_REQ = cc.choice("--type", vs.LAMP_TYPES, required=True, dest="lamp_type")
WAVELENGTH_ARGS = (
    cc.opt("--wavelength-angstrom", "wavelength_angstrom"),
    cc.int_arg("--wavelength-milli-angstrom", dest="wavelength_milli_angstrom"),
)
REST_ARGS = (
    cc.opt("--rest-wavelength-angstrom", "rest_wavelength_angstrom"),
    cc.int_arg("--rest-wavelength-milli-angstrom", dest="rest_wavelength_milli_angstrom"),
)
CONFIG_OPT = cc.opt("--config", "config_code")
LAMP_OPT = cc.opt("--lamp", "lamp_code")
WINDOW_ARGS = (
    cc.int_arg("--min-wavelength-milli-angstrom", dest="min_wavelength_milli_angstrom"),
    cc.int_arg("--max-wavelength-milli-angstrom", dest="max_wavelength_milli_angstrom"),
)
MEASUREMENT_ARGS = (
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
