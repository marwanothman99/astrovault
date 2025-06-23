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

The coating table is deliberately small and physical. Aluminium is
the workhorse primary coating: a fresh cap of 9300 bps and a steady
25 bps per month of oxidation and dust-driven loss. Bare silver
starts near 9900 bps but tarnishes fastest at 60 bps per month, so
it only wins where the recoat cycle is short. Protected silver
trades a little fresh reflectivity (9700 bps) for a third of bare
silver's ageing rate. Gold is the infrared choice, capped at
9800 bps and losing only 10 bps per month, while a dielectric stack
barely ages at all (5 bps per month, cap 9950 bps) at the price of
a narrower useful band. These are planning rates for scheduling
recoats, not substitutes for the measured reflectivity recorded at
inspections and cleanings; the variance between measurement and
model is exactly the signal that a coating is ageing faster or
slower than its declared rate.

Cleaning methods are ordered by invasiveness. CO2 snow is the
routine in-situ method and the only one normally used on an
installed primary. A wet wash needs the mirror accessible and
dry afterwards, and contact cleaning is the last resort because
every contact risks the coating it is trying to save. The method
is recorded with every cleaning so the effectiveness report can
separate a method that stops helping from a coating that is done.

Image-quality sources keep their provenance because they do not
measure quite the same thing. A DIMM measures the free atmosphere
above the site, a monitor may sit inside the dome's own seeing, a
science-frame estimate includes the telescope and instrument, and
a manual entry is an operator's judgement. The nightly summary
counts readings by source beside its order statistics so a median
built mostly from manual entries is never mistaken for a DIMM
median. Seeing thresholds default to 0.8, 1.0, and 1.5 arcseconds:
the fractions of the night below each are the numbers queue
scheduling and proposal constraints are usually argued in.

Throughput and the exposure calculator share these units with the
detector model: throughput in basis points of incident light, the
zeropoint as the magnitude giving one electron per second, and
extinction in milli-magnitudes per airmass. A relative throughput
decline worse than 500 bps between successive measurements of one
instrument and filter fails the trend report by default, because a
five-percent step is the size of a coating or filter problem rather
than measurement noise. The exposure calculator's bounds keep a
plan inside one night and one detector: target SNR, airmass, and
pixel scale are capped at declared maxima, and the default maximum
exposure is a full day, beyond which a target is refused as
unreachable instead of answered with an unusable number.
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
