"""Declared vocabularies: minor planets and occultations.

Orbital elements are exact integers in storage: semi-major
axis in milli-AU, eccentricity in micro-units, inclination,
node, argument of perihelion, and mean anomaly in
milli-degrees at a decimal epoch in micro-years, and absolute
magnitude H in milli-magnitudes. Decimal text spellings parse
exactly into those units; a value finer than the stored unit
is refused, never rounded. Trigonometry in the ephemeris is
float, honestly, and rounds at the reporting boundary.

Eccentricity is capped below 0.9: the Newton Kepler solver
declares that bound and refuses beyond it rather than
returning an unconverged anomaly for a near-parabolic orbit
this catalogue does not claim to handle. Angles that wrap
(node, perihelion, mean anomaly) live in [0, 360) degrees;
inclination in [0, 180]. Semi-major axis runs 0.1 to 100 AU,
covering near-Earth objects through scattered-disc bodies
without admitting a unit slip (kilometres in an AU field).

A minor planet is ``numbered`` once its orbit earns a
permanent number, ``unnumbered`` while provisional, and
``lost`` when the arc no longer supports recovery.
Ephemerides still compute for a lost object -- a recovery
search needs a predicted place -- but the payload flags it
and the command exits partial. An occultation event is
``predicted``, then ``observed``, ``missed``, or
``cancelled``; a positive report moves a predicted event to
observed in the same transaction, while missed is an
operator judgement no single negative report may make.
Reports are ``positive`` (star vanished and returned, exact
seconds) or ``negative`` (monitored, nothing happened).
"""

from __future__ import annotations

MINOR_PLANET_STATUSES = ("numbered", "unnumbered", "lost")
# Provisional objects earn a number or are lost; a numbered
# object can be lost; a lost object is recovered as either.
MINOR_PLANET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "numbered": ("lost",),
    "unnumbered": ("numbered", "lost"),
    "lost": ("numbered", "unnumbered"),
}

OCCULTATION_STATUSES = ("predicted", "observed", "missed", "cancelled")
# Predicted resolves to an outcome or is cancelled; a
# cancelled prediction may be reinstated; outcomes are final.
OCCULTATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "predicted": ("observed", "missed", "cancelled"),
    "observed": (),
    "missed": (),
    "cancelled": ("predicted",),
}

REPORT_OUTCOMES = ("positive", "negative")

MIN_SEMI_MAJOR_MILLI_AU = 100
MAX_SEMI_MAJOR_MILLI_AU = 100_000
MIN_ECCENTRICITY_MICRO = 0
# The Kepler solver's declared bound: e < 0.9.
MAX_ECCENTRICITY_MICRO = 899_999
MIN_INCLINATION_MILLI_DEG = 0
MAX_INCLINATION_MILLI_DEG = 180_000
MIN_ANGLE_MILLI_DEG = 0
MAX_ANGLE_MILLI_DEG = 359_999
MIN_H_MILLI = -5_000
MAX_H_MILLI = 35_000
MIN_EPOCH_MICRO_YEAR = 1_800_000_000
MAX_EPOCH_MICRO_YEAR = 2_200_000_000

MIN_SHADOW_WIDTH_KM = 1
MAX_SHADOW_WIDTH_KM = 100_000
MIN_SHADOW_VELOCITY_MILLI_KM_S = 100
MAX_SHADOW_VELOCITY_MILLI_KM_S = 200_000
MIN_PROBABILITY_BPS = 0
MAX_PROBABILITY_BPS = 10_000
# A chord longer than the shadow by more than a tenth is a
# data error (wrong event, wrong clock), not a measurement.
CHORD_WIDTH_TOLERANCE_BPS = 1_000
MAX_REPORT_DURATION_SECONDS = 3_600
MIN_CROSS_TRACK_OFFSET_KM = -100_000
MAX_CROSS_TRACK_OFFSET_KM = 100_000
# Chord fit needs at least two positive chords (four
# endpoints) before a circle is stated at all.
MIN_CHORDS_FOR_FIT = 2
MAX_EPHEMERIS_ROWS = 1_000
MAX_EPHEMERIS_SPAN_DAYS = 3_662
