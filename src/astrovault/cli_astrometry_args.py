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

from astrovault import cli_args as ca
from astrovault import vocab_astrometry as va

CENTRE_ARGS = (
    ca.opt("--centre-ra-deg", "centre_ra_deg"),
    ca.opt("--centre-dec-deg", "centre_dec_deg"),
    ca.opt("--centre-ra", "centre_ra_sexagesimal"),
    ca.opt("--centre-dec", "centre_dec_sexagesimal"),
    ca.int_arg("--centre-ra-microarcsec", dest="centre_ra_microarcsec"),
    ca.int_arg("--centre-dec-microarcsec", dest="centre_dec_microarcsec"),
)
SKY_ARGS = ca.SKY_POSITION_ARGS
LON_LAT_ARGS = (
    ca.opt("--lon-deg", "longitude_deg"),
    ca.opt("--lat-deg", "latitude_deg"),
    ca.int_arg("--lon-microarcsec", dest="longitude_microarcsec"),
    ca.int_arg("--lat-microarcsec", dest="latitude_microarcsec"),
    ca.opt("--ra", "ra_sexagesimal"),
    ca.opt("--dec", "dec_sexagesimal"),
)
EPOCH_ARGS = (
    ca.opt("--epoch"),
    ca.int_arg("--epoch-micro-year", dest="epoch_micro_year"),
)
REFERENCE_EPOCH_ARGS = (
    ca.opt("--reference-epoch", "reference_epoch"),
    ca.int_arg("--reference-epoch-micro-year", dest="reference_epoch_micro_year"),
)
FROM_EPOCH_ARGS = (
    ca.opt("--from-epoch", "from_epoch"),
    ca.int_arg("--from-epoch-micro-year", dest="from_epoch_micro_year"),
)
TO_EPOCH_ARGS = (
    ca.opt("--to-epoch", "to_epoch"),
    ca.int_arg("--to-epoch-micro-year", dest="to_epoch_micro_year"),
)
PLATE_SCALE_ARGS = (
    ca.opt("--plate-scale", "plate_scale"),
    ca.int_arg("--plate-scale-milli-arcsec", dest="plate_scale_milli_arcsec_per_pixel"),
)
ROTATION_ARGS = (
    ca.opt("--rotation"),
    ca.int_arg("--rotation-milli-deg", dest="rotation_milli_deg"),
)
RMS_ARGS = (
    ca.opt("--rms"),
    ca.int_arg("--rms-milli-arcsec", dest="rms_milli_arcsec"),
)
REFERENCE_PIXEL_ARGS = (
    ca.opt("--reference-pixel-x", "reference_pixel_x"),
    ca.int_arg("--reference-pixel-x-milli", dest="reference_pixel_x_milli"),
    ca.opt("--reference-pixel-y", "reference_pixel_y"),
    ca.int_arg("--reference-pixel-y-milli", dest="reference_pixel_y_milli"),
)
PIXEL_ARGS = (
    ca.opt("--x"),
    ca.int_arg("--x-milli", dest="x_milli"),
    ca.opt("--y"),
    ca.int_arg("--y-milli", dest="y_milli"),
)
OFFSET_ARGS = (
    ca.opt("--ra-offset", "ra_offset"),
    ca.int_arg("--ra-offset-microarcsec", dest="ra_offset_microarcsec"),
    ca.opt("--dec-offset", "dec_offset"),
    ca.int_arg("--dec-offset-microarcsec", dest="dec_offset_microarcsec"),
)
UNCERTAINTY_ARGS = (
    ca.opt("--uncertainty"),
    ca.int_arg("--uncertainty-milli-arcsec", dest="uncertainty_milli_arcsec"),
)
RADIUS_ARGS = (
    ca.opt("--radius"),
    ca.int_arg("--radius-milli-arcsec", dest="radius_milli_arcsec"),
)
RIGHT_ARGS = (
    ca.opt("--right-targets", "right_targets"),
    ca.opt("--right-catalogue", "right_catalogue"),
    *RADIUS_ARGS,
)
PARALLAX_ARGS = (
    ca.opt("--parallax"),
    ca.int_arg("--parallax-milli-arcsec", dest="parallax_milli_arcsec"),
)
APPARENT_MAGNITUDE_ARGS = (
    ca.opt("--apparent-magnitude", "apparent_magnitude"),
    ca.int_arg("--apparent-magnitude-milli", dest="apparent_magnitude_milli"),
)
METHOD_REQ = ca.choice("--method", va.POSITION_METHODS, required=True, dest="method")
METHOD_OPT = ca.choice("--method", va.POSITION_METHODS, dest="method")
QUALITY_OPT = ca.choice("--quality", va.POSITION_QUALITIES, dest="quality")
QUALITY_RECORD = ca.arg("--quality", choices=va.POSITION_QUALITIES, default="good", dest="quality")
STATUS_CREATE = ca.arg("--status", choices=("draft", "active"), default="draft", dest="status")
INCLUDE_SUSPECT = ca.arg("--include-suspect", action="store_true", dest="include_suspect")
NOTES_OPT = ca.opt("--notes")
SOLUTION_OPT = ca.opt("--solution", "solution_code")
