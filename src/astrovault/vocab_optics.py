"""Declared vocabularies: optics lifecycle and image quality.

Exact integer units throughout: mirror diameter in milli-metres,
reflectivity and throughput in basis points, seeing and ellipticity in
milli-arcseconds / milli-units, sky brightness in milli-magnitudes per
square arcsecond, extinction and zeropoint in milli-magnitudes (per
airmass for extinction), and pixel scale in milli-arcseconds.

Reflectivity degradation is a documented planning model, not a
measurement: each coating type loses a declared number of basis points
per calendar month since ``coated_on``, pro-rated by the exact fraction
of the current calendar month elapsed, with the loss floored to whole
basis points so a prediction never overstates the damage. A fresh
coating also has a declared reflectivity cap per type; a measured fresh
reflectivity, a recoating result, and a cleaning result may not exceed
the cap of the coating they claim, because a number above the physical
cap is a recording error, not a triumph. The recoat threshold is the
predicted reflectivity below which a mirror is due for recoating.
"""

from __future__ import annotations

MIRROR_ROLES = ("primary", "secondary", "tertiary", "fold")
MIRROR_SUBSTRATES = (
    "borosilicate",
    "zerodur",
    "ule",
    "fused-silica",
    "silicon-carbide",
    "beryllium",
    "other",
)
MIRROR_COATINGS = ("aluminium", "silver", "gold", "protected-silver", "dielectric")
MIRROR_STATUSES = ("installed", "stored", "in-coating", "retired")
MIRROR_EVENTS = ("install", "remove", "coat", "clean", "inspect")

# Diameter bounds in milli-metres: 10 mm fold mirrors to a 40 m primary.
MIRROR_MIN_DIAMETER_MILLI_M = 10
MIRROR_MAX_DIAMETER_MILLI_M = 40_000

# Fresh-coating reflectivity cap per coating type, in basis points.
COATING_FRESH_CAP_BPS = {
    "aluminium": 9300,
    "silver": 9900,
    "gold": 9800,
    "protected-silver": 9700,
    "dielectric": 9950,
}
# Linear degradation per calendar month since coating, basis points.
# Bare silver tarnishes fastest; dielectric stacks barely age.
COATING_DEGRADATION_BPS_PER_MONTH = {
    "aluminium": 25,
    "silver": 60,
    "gold": 10,
    "protected-silver": 20,
    "dielectric": 5,
}
# Predicted reflectivity below this (85.00%) means recoat due.
MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS = 8500

CLEANING_METHODS = ("co2-snow", "wet-wash", "contact")

IQ_SOURCES = ("dimm", "monitor", "science-frame", "manual")
# Seeing bounds match environmental readings: 0.001 to 10 arcseconds.
IQ_MIN_SEEING_MILLI_ARCSEC = 1
IQ_MAX_SEEING_MILLI_ARCSEC = 10_000
# Ellipticity is a milli-unit fraction of one (0 round, 1000 a line).
IQ_MAX_ELLIPTICITY_MILLI = 1000
# Sky brightness milli-mag/arcsec^2: bright moon to darkest site.
IQ_MIN_SKY_BRIGHTNESS_MILLI_MAG = 8000
IQ_MAX_SKY_BRIGHTNESS_MILLI_MAG = 28_000
# Extinction milli-mag per airmass, shared by IQ and throughput rows.
MAX_EXTINCTION_MILLI_MAG_PER_AIRMASS = 2000
# Default seeing thresholds for the nightly fraction-below report.
IQ_DEFAULT_SEEING_THRESHOLDS_MILLI = (800, 1000, 1500)

# Throughput zeropoint: magnitude giving one electron per second.
THROUGHPUT_MAX_ZEROPOINT_MILLI_MAG = 40_000
# A latest-vs-previous relative decline worse than this (5.00%) fails
# the trend report; the operator may declare another tolerance.
THROUGHPUT_DEFAULT_MAX_DECLINE_BPS = 500

# Exposure calculator bounds: target SNR in milli-units, airmass in
# milli-units, pixel scale in milli-arcseconds per pixel.
EXPOSURE_MIN_TARGET_SNR_MILLI = 1
EXPOSURE_MAX_TARGET_SNR_MILLI = 1_000_000
EXPOSURE_MAX_AIRMASS_MILLI = 10_000
EXPOSURE_MAX_PIXEL_SCALE_MILLI_ARCSEC = 60_000
EXPOSURE_DEFAULT_MAX_SECONDS = 86_400
