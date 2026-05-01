"""Declared vocabularies: astrometry, positions, and cross-matching.

Angles are exact integers everywhere storage is involved. Sky
positions are micro-arcseconds (the unit survey fields and
transients already use), plate scale and RMS and positional
uncertainty are milli-arcseconds, rotation is milli-degrees,
reference pixels are milli-pixels, and epochs are decimal years
in micro-years -- 2027.5 is 2027500000 -- so a proper-motion
slope over decades never accumulates binary-float error in its
inputs. Trigonometry itself is float, honestly: a tangent-plane
projection cannot be integer arithmetic, so the pure functions
state their rounding at the reporting boundary (whole
micro-arcseconds, half-even) and the stored integers remain the
truth a later reader recomputes from.

A solution is ``draft`` while its operator inspects residuals,
``active`` while it is the one transform an exposure's pixels
are read through, and ``superseded`` once a better fit replaces
it. Superseded is history, not deletion: a position measured
through last season's solution stays reproducible, and rollback
is re-activating the superseded row, which supersedes the
incumbent in the same transaction. At most one solution is
active per exposure (and per product); the partial unique
indexes in migration 25 are the schema's half of that promise.

Position methods name how a centroid was earned -- ``centroid``,
``psf-fit``, ``cross-correlation``, ``manual``, ``catalogue``,
or ``differential`` against reference stars -- because a
catalogue position and a differential position have different
systematics and a proper-motion fit mixing them should do so
knowingly. Quality words match photometry (``good``,
``suspect``, ``rejected``) so an operator's vocabulary for
condemning a measurement is learned once; analysis reads good
measurements, suspect only on request, rejected never.

Bounds refuse unit slips without refusing science. Plate scale
runs from a milli-arcsecond per pixel (adaptive-optics cameras)
to ten arcseconds per pixel (a finder scope); RMS and
uncertainty cap at a degree, past which the number is a
coordinate pasted into the wrong field. Epochs span 1800 to
2200, covering photographic plate archives and any programme
now being planned. Offsets from a target's nominal position
cap at five degrees: a larger "offset" is a different object,
and recording it against this target would poison every fit.

Why offsets are east-positive great-circle arcs
------------------------------------------------
The RA offset stored beside a measurement is
``delta-alpha * cos(dec)`` -- the actual eastward arc on the
sky -- not raw delta-alpha, which inflates near the poles
until it means nothing. Proper motion in RA is conventionally
quoted the same way (``mu_alpha*``), so the stored offset, the
fitted slope, and the catalogue convention are one quantity.
Declination offset needs no such factor and is stored plain.

Analysis caps and outlier words
-------------------------------
A fit judges at most the declared measurement cap and refuses
a longer series with its count shown, never truncating. An
outlier is a residual beyond three times the measurement's own
stated uncertainty: the operator's error bar is the claim, and
the flag says the fit and the claim disagree. Nothing is
rejected automatically; the flag is reported and the fit
stands, reproducible from the stored rows.

Words are stable contracts
--------------------------
Status, method, quality, and frame words are stored in rows
and branched on by scripts. Renaming one is a migration and a
changelog entry, never a tidy-up; new words join by
declaration beside the bounds that govern them.
"""

from __future__ import annotations

SOLUTION_STATUSES = ("draft", "active", "superseded")
# Drafts activate or are abandoned to superseded; the active
# solution is superseded by its replacement; a superseded
# solution may be re-activated as rollback, never edited back
# into a draft whose residuals nobody re-inspected.
SOLUTION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "superseded"),
    "active": ("superseded",),
    "superseded": ("active",),
}

POSITION_METHODS = (
    "centroid",
    "psf-fit",
    "cross-correlation",
    "manual",
    "catalogue",
    "differential",
)
POSITION_QUALITIES = ("good", "suspect", "rejected")

FRAME_NAMES = ("equatorial", "galactic", "ecliptic")

MIN_PLATE_SCALE_MILLI_ARCSEC = 1
MAX_PLATE_SCALE_MILLI_ARCSEC = 10_000
MIN_ROTATION_MILLI_DEG = -179_999
MAX_ROTATION_MILLI_DEG = 180_000
MIN_RMS_MILLI_ARCSEC = 0
MAX_RMS_MILLI_ARCSEC = 3_600_000
MAX_MATCHED_STARS = 10_000_000
# Three matched stars are the fewest that can define centre,
# scale, and rotation with a residual left to judge; activation
# refuses fewer, however good the claimed RMS looks.
MIN_MATCHED_STARS_ACTIVE = 3
MIN_IMAGE_PIXELS = 1
MAX_IMAGE_PIXELS = 1_000_000
MAX_REFERENCE_PIXEL_MILLI = 10_000_000_000

MIN_EPOCH_MICRO_YEAR = 1_800_000_000
MAX_EPOCH_MICRO_YEAR = 2_200_000_000
MIN_UNCERTAINTY_MILLI_ARCSEC = 1
MAX_UNCERTAINTY_MILLI_ARCSEC = 3_600_000
# Five degrees of arc in micro-arcseconds: the offset sanity cap.
MAX_OFFSET_MICROARCSEC = 18_000_000_000

MIN_PARALLAX_MILLI_ARCSEC = 1
MAX_PARALLAX_MILLI_ARCSEC = 100_000
MIN_RADIUS_MILLI_ARCSEC = 1
MAX_RADIUS_MILLI_ARCSEC = 36_000_000
MAX_CROSSMATCH_TARGETS = 5_000

MAX_ANALYSIS_MEASUREMENTS = 5_000
MIN_PROPER_MOTION_POINTS = 2
MIN_PARALLAX_POINTS = 4
# A parallax fit needs epochs spread across seasons; a quarter
# year of span is the least that separates the annual term from
# proper motion at all, and the solver still refuses a design
# that turns out singular (same-season epochs every year).
MIN_PARALLAX_SPAN_MICRO_YEARS = 250_000
OUTLIER_SIGMA = 3
