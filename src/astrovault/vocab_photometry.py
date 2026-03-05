"""Declared vocabularies: photometry and variable-star light curves.

Magnitudes are exact integer milli-magnitudes everywhere (12.345
mag is 12345), uncertainties likewise, and airmass is integer
milli-units (1.250 is 1250), so a differential offset, a median
zero-point, and an extinction slope never accumulate binary-float
error. Brighter is smaller, as magnitudes have always been; the
code never flips the sign to make a light curve look like a flux
curve, and payloads state the convention where a reader might
forget it.

Filters are the broadband set a photometric programme actually
calibrates in -- Johnson-Cousins UBVRI, Sloan griz, and ``clear``
for unfiltered work whose zero-point is still a real, reportable
number. Narrowband filters are deliberately absent: an H-alpha
magnitude has no standard-star catalogue behind it in this
system, and admitting the spelling would invite calibrations
nobody can check. Quality flags separate ``good`` points (the
only ones analysis uses by default) from ``suspect`` points an
operator keeps but distrusts and ``rejected`` points kept purely
as history; rejection is a flag, never a deletion, so a published
light curve stays reproducible after a point is condemned.

Standard stars are ``candidate`` until their catalogue magnitudes
are trusted, ``active`` while they anchor zero-points and
extinction fits, and ``retired`` when variability or a revised
catalogue disqualifies them; a retired standard may return to
candidate for re-vetting but never straight to active. Eclipse
kinds are ``primary`` and ``secondary`` because the two minima of
an eclipsing binary are different events with different depths,
and an O-C fit that mixed them would fit neither.

Bounds refuse nonsense without refusing science. Magnitudes run
from -10 (brighter than any star, headroom for a bright comet or
a calibration lamp mistaken for one) to 40 (far below any
ground-based limit). Uncertainty is positive and at most ten
magnitudes, past which the point carries no information.
Airmass starts at 1.000 -- the zenith -- because a smaller value
is a unit error, not an observation.
"""

from __future__ import annotations

PHOTOMETRY_FILTERS = ("U", "B", "V", "R", "I", "g", "r", "i", "z", "clear")
POINT_QUALITIES = ("good", "suspect", "rejected")

STANDARD_STATUSES = ("candidate", "active", "retired")
# Candidates activate or are dropped; active standards retire;
# a retired standard re-enters only as a candidate for re-vetting.
STANDARD_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "candidate": ("active", "retired"),
    "active": ("retired",),
    "retired": ("candidate",),
}

ECLIPSE_KINDS = ("primary", "secondary")

MIN_MAGNITUDE_MILLI = -10_000
MAX_MAGNITUDE_MILLI = 40_000
MIN_UNCERTAINTY_MILLI = 1
MAX_UNCERTAINTY_MILLI = 10_000
MIN_AIRMASS_MILLI = 1_000
MAX_AIRMASS_MILLI = 10_000
MIN_DEPTH_MILLI = 1
MAX_DEPTH_MILLI = 20_000
MIN_ECLIPSE_UNCERTAINTY_SECONDS = 1
MAX_ECLIPSE_UNCERTAINTY_SECONDS = 86_400

# Analysis caps: a light curve judged in one command is bounded so
# exact Fraction statistics stay a stated, finite job.
MAX_ANALYSIS_POINTS = 5_000
MIN_PERIOD_SEARCH_POINTS = 8
# Classification thresholds, declared once so the suggestion rules
# in ``lightcurve`` and their tests read the same numbers. These
# are heuristics, stated as such in every payload.
STABLE_REDUCED_CHI2_MILLI = 2_000
STABLE_AMPLITUDE_SIGMA_MULTIPLE = 3
STABLE_AMPLITUDE_FLOOR_MILLI = 20
PERIODIC_MIN_POWER_MILLI = 500
PERIODIC_AMPLITUDE_SIGMA_MULTIPLE = 3
ECLIPSE_MIN_DEPTH_MILLI = 100
# A narrow eclipse is not sinusoidal, so its Lomb-Scargle power
# is honestly modest; the shape check uses this lower floor.
ECLIPSE_MIN_POWER_MILLI = 150
ECLIPSE_NARROW_BINS = 2
CLASSIFY_PHASE_BINS = 20
