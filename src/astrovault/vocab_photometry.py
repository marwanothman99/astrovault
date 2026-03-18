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

Bounds and why they are generous
-------------------------------
The magnitude bounds (-10 to +40) and uncertainty bounds (a
milli-magnitude to ten magnitudes) are sanity rails, not
astrophysics: they refuse a slipped decimal point or a flux
value pasted into a magnitude field, while admitting every real
measurement from the Sun to the faintest follow-up target. A
bound that refuses real data teaches operators to work around
the system; a bound that admits a typo teaches them the system
cannot be trusted. The declared bounds are the widest that
still catch the realistic accidents, and widening one is a
vocabulary change with a changelog entry, not a quiet edit.

Classification thresholds
-------------------------
The thresholds below are triage heuristics and are named as
such in every payload that uses them. A stable verdict needs
both a small reduced chi-square and a small amplitude, because
either alone lies: honest uncertainties on a variable star give
a large chi-square, and underestimated uncertainties on a quiet
star give a large chi-square too, while amplitude alone cannot
tell a faint variable from noise. The eclipsing rule demands a
narrow, deep folded minimum carrying the whole p95-p5
amplitude, because a sinusoid's deepest phase bin is only about
half its amplitude deep -- that single inequality is what keeps
ordinary pulsators out of the eclipsing bin. None of this is a
catalogue classification, and the reason codes exist so an
operator can see exactly which rule fired and disagree with it
informedly.

Analysis caps
-------------
The point cap for one analysis is a refusal bound, not a
truncation: a series longer than the cap is refused with its
count shown, so the operator narrows the filter or instrument
deliberately instead of receiving statistics over a silently
chosen prefix. The period-search floor exists because a
Lomb-Scargle peak from a handful of points is numerology; below
the floor the honest answer is "insufficient data", stated as
a classification rather than an error, because the star may
simply be new.

Filter set rationale
--------------------
The admitted filters are the broadband systems with standard
catalogues behind them in this programme: Johnson-Cousins
UBVRI for classical photometry, Sloan griz for survey follow-up,
and clear for unfiltered work whose zero-point is still
reportable. Admitting a filter spelling is admitting a
calibration claim; a filter with no standards behind it would
produce magnitudes nobody can calibrate, stored indistinguishably
from calibrated ones. New filters join this tuple in a reviewed
vocabulary change beside the catalogue that supports them.

Quality words are workflow states
---------------------------------
``good``, ``suspect``, and ``rejected`` are not grades of
truth but workflow states an operator moves points between as
knowledge improves: a suspect point investigated and cleared
returns to good, audited; a good point condemned by a later
flat-field discovery becomes rejected, audited. Analysis reads
the current state, and the audit trail preserves the history
of belief about each point.

Depth bounds
------------
Eclipse depth is bounded between a milli-magnitude and twenty
magnitudes: a depth of zero is not an eclipse, and a depth
beyond twenty is a unit error. The bound admits total eclipses
of faint companions while refusing nonsense.

Thresholds are reviewed like code
---------------------------------
Classification thresholds live in this vocabulary, in the
open, where changing one is a diff a reviewer can argue with.
A threshold buried in a function body would change verdicts
without ever appearing in a changelog.

Words are stable contracts
--------------------------
Filter, quality, status, and kind words are stored in rows and
branched on by scripts, so renaming one is a migration and a
changelog entry, never a tidy-up. New words join by declaration
beside the bounds that govern them.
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
