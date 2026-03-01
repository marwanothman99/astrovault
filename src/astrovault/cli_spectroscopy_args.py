"""Shared spectroscopy CLI argument shapes.

Decimal angstrom beside integer milli-angstrom, milli-pixels for
fit matches, nano-unit coefficients for imported solutions, and
lamp types in their chemical capitalisation as argparse choices
so ``thar`` fails before the database opens. Declared once here;
the lamp, wavesol, and feature group modules compose them.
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
