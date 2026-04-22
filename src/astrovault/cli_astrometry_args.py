"""Shared astrometry CLI argument shapes.

Exact-unit pairs declared once -- decimal text beside integer
units -- so solutions, measurements, fits, and cross-matching
spell epochs, scales, uncertainties, and radii identically.
The CLI converts nothing; both spellings travel to the domain,
which refuses ambiguity with a typed code a script can branch
on. Sky positions arrive in the three spellings the coordinate
module already owns (decimal degrees, sexagesimal,
micro-arcseconds), centre-prefixed for solutions so a create
command's flags read as the row they build.

Defaults are domain defaults, not argparse accidents: quality
defaults to ``good`` in the domain signature, and the flag
here carries no default of its own beyond absent, so the
recorded default is stated in one place. Notes on update
commands are optional-with-None, never the shared empty-string
shape, because an update that did not mention notes must not
clear them.
"""

from __future__ import annotations

from astrovault import cli_common as cc
from astrovault import vocab_astrometry as va

CENTRE_ARGS = (
    cc.opt("--centre-ra-deg", "centre_ra_deg"),
    cc.opt("--centre-dec-deg", "centre_dec_deg"),
    cc.opt("--centre-ra", "centre_ra_sexagesimal"),
    cc.opt("--centre-dec", "centre_dec_sexagesimal"),
    cc.int_arg("--centre-ra-microarcsec", dest="centre_ra_microarcsec"),
    cc.int_arg("--centre-dec-microarcsec", dest="centre_dec_microarcsec"),
)
SKY_ARGS = (
    cc.opt("--ra-deg", "ra_deg"),
    cc.opt("--dec-deg", "dec_deg"),
    cc.opt("--ra", "ra_sexagesimal"),
    cc.opt("--dec", "dec_sexagesimal"),
    cc.int_arg("--ra-microarcsec", dest="ra_microarcsec"),
    cc.int_arg("--dec-microarcsec", dest="dec_microarcsec"),
)
LON_LAT_ARGS = (
    cc.opt("--lon-deg", "longitude_deg"),
    cc.opt("--lat-deg", "latitude_deg"),
    cc.int_arg("--lon-microarcsec", dest="longitude_microarcsec"),
    cc.int_arg("--lat-microarcsec", dest="latitude_microarcsec"),
    cc.opt("--ra", "ra_sexagesimal"),
    cc.opt("--dec", "dec_sexagesimal"),
)
EPOCH_ARGS = (
    cc.opt("--epoch"),
    cc.int_arg("--epoch-micro-year", dest="epoch_micro_year"),
)
REFERENCE_EPOCH_ARGS = (
    cc.opt("--reference-epoch", "reference_epoch"),
    cc.int_arg("--reference-epoch-micro-year", dest="reference_epoch_micro_year"),
)
FROM_EPOCH_ARGS = (
    cc.opt("--from-epoch", "from_epoch"),
    cc.int_arg("--from-epoch-micro-year", dest="from_epoch_micro_year"),
)
TO_EPOCH_ARGS = (
    cc.opt("--to-epoch", "to_epoch"),
    cc.int_arg("--to-epoch-micro-year", dest="to_epoch_micro_year"),
)
PLATE_SCALE_ARGS = (
    cc.opt("--plate-scale", "plate_scale"),
    cc.int_arg("--plate-scale-milli-arcsec", dest="plate_scale_milli_arcsec_per_pixel"),
)
ROTATION_ARGS = (
    cc.opt("--rotation"),
    cc.int_arg("--rotation-milli-deg", dest="rotation_milli_deg"),
)
RMS_ARGS = (
    cc.opt("--rms"),
    cc.int_arg("--rms-milli-arcsec", dest="rms_milli_arcsec"),
)
REFERENCE_PIXEL_ARGS = (
    cc.opt("--reference-pixel-x", "reference_pixel_x"),
    cc.int_arg("--reference-pixel-x-milli", dest="reference_pixel_x_milli"),
    cc.opt("--reference-pixel-y", "reference_pixel_y"),
    cc.int_arg("--reference-pixel-y-milli", dest="reference_pixel_y_milli"),
)
PIXEL_ARGS = (
    cc.opt("--x"),
    cc.int_arg("--x-milli", dest="x_milli"),
    cc.opt("--y"),
    cc.int_arg("--y-milli", dest="y_milli"),
)
OFFSET_ARGS = (
    cc.opt("--ra-offset", "ra_offset"),
    cc.int_arg("--ra-offset-microarcsec", dest="ra_offset_microarcsec"),
    cc.opt("--dec-offset", "dec_offset"),
    cc.int_arg("--dec-offset-microarcsec", dest="dec_offset_microarcsec"),
)
UNCERTAINTY_ARGS = (
    cc.opt("--uncertainty"),
    cc.int_arg("--uncertainty-milli-arcsec", dest="uncertainty_milli_arcsec"),
)
RADIUS_ARGS = (
    cc.opt("--radius"),
    cc.int_arg("--radius-milli-arcsec", dest="radius_milli_arcsec"),
)
PARALLAX_ARGS = (
    cc.opt("--parallax"),
    cc.int_arg("--parallax-milli-arcsec", dest="parallax_milli_arcsec"),
)
APPARENT_MAGNITUDE_ARGS = (
    cc.opt("--apparent-magnitude", "apparent_magnitude"),
    cc.int_arg("--apparent-magnitude-milli", dest="apparent_magnitude_milli"),
)
METHOD_REQ = cc.choice("--method", va.POSITION_METHODS, required=True, dest="method")
METHOD_OPT = cc.choice("--method", va.POSITION_METHODS, dest="method")
QUALITY_OPT = cc.choice("--quality", va.POSITION_QUALITIES, dest="quality")
QUALITY_RECORD = cc.arg("--quality", choices=va.POSITION_QUALITIES, default="good", dest="quality")
STATUS_CREATE = cc.arg("--status", choices=("draft", "active"), default="draft", dest="status")
INCLUDE_SUSPECT = cc.arg("--include-suspect", action="store_true", dest="include_suspect")
NOTES_OPT = cc.opt("--notes")
SOLUTION_OPT = cc.opt("--solution", "solution_code")
