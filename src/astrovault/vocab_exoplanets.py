"""Declared vocabularies: exoplanet transit and radial-velocity programs.

A planet candidate is a periodic signal attached to a catalogue
target. Its ephemeris is exact integer arithmetic: the period and
the reference epoch (a BJD-like decimal day count, Julian-date
scale) are stored in micro-days, so a predicted centre
``epoch + cycle * period`` never accumulates float error however
many cycles from the epoch it lies. Uncertainties ride in the same
micro-day unit. Durations are whole minutes and depths whole parts
per million, the units follow-up scheduling actually quotes.

Bounds are declared here once: periods from 0.01 day to a century,
epochs on the Julian-date scale between 2400000 and 2600000 (about
1858 to 2405) so a centre always converts to a UTC instant,
durations up to two days, and depths up to a total eclipse. The
epoch is *BJD-like*: Astrovault treats the day count as UTC on the
Julian scale and applies no barycentric, TDB, or light-travel
correction — planning-grade honesty, stated wherever a centre is
reported as an instant.

Why micro-days: a period quoted to six decimals (2.500001 days)
survives exactly, a centre a thousand cycles out is still exact,
and the unit converts to time without fractions (one micro-day
is 86.4 milliseconds, 86400 microseconds). Finer structure —
transit-timing variations at the second level — belongs in the
observed centres and their residuals, not in a seventh decimal
nobody measured. The declared bounds are deliberately wider
than any real catalogue entry and narrower than nonsense: a
0.01-day period is an ultra-short-period planet at the edge of
physical plausibility, a century period will not transit twice
in a career, and an epoch outside JD 2400000-2600000 is a
data-entry error (a truncated or doubled digit) far more often
than a discovery. Depth is capped at a total eclipse because a
deeper "transit" is a different phenomenon wearing the wrong
label. Discovery methods are the standard catalogue vocabulary;
``other`` exists so an unusual claim is recorded honestly
instead of being forced into a method it did not use. The
status lifecycle allows a confirmed planet to become a false
positive and a false positive to return to candidate, because
both happen in real follow-up; retirement is reversible for the
same reason. Nothing here deletes a candidate: the record of a
refuted signal is what stops the next survey re-announcing it.

The caps deserve the same reading. A predict range of ten
years and an observable range of one year are planning
horizons, not physics: beyond them a caller is almost
certainly iterating by accident, and the scan caps turn that
accident into a stated partial answer instead of a hung
terminal. The periodogram caps multiply out to a declared
worst case — 5000 velocities by 50000 frequencies is 25
million evaluations, seconds of pure Python — so the cost of
a request is knowable before it runs, which is what makes a
pure-Python Lomb-Scargle acceptable in a CLI at all. Phase
bins stop at 50 because a bin narrower than the phase
uncertainty of the period is decoration. Priority weights
sum to 10000 basis points by construction; changing one
without the others breaks that invariant, and the tests
assert the decomposition so the break is loud.

One asymmetry is deliberate: transit depth is bounded above
by a total eclipse, but radial velocity is bounded only by
the absurd, because a spectrograph can legitimately record a
stellar binary's hundred kilometres per second on a target
catalogued for planets, and refusing it would lose the very
observation that reclassifies the system.
"""

from __future__ import annotations

CANDIDATE_STATUSES = ("candidate", "confirmed", "false-positive", "retired")
# A candidate is confirmed or refuted by follow-up; either verdict can
# be revisited (a confirmed planet can still prove a false positive),
# and retirement is the quiet end for signals nobody will chase.
CANDIDATE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "candidate": ("confirmed", "false-positive", "retired"),
    "confirmed": ("false-positive", "retired"),
    "false-positive": ("candidate", "retired"),
    "retired": ("candidate",),
}

DISCOVERY_METHODS = (
    "transit",
    "radial-velocity",
    "direct-imaging",
    "microlensing",
    "transit-timing",
    "astrometry",
    "pulsar-timing",
    "other",
)

# One observed transit window: a detection, a clean non-detection
# (the window was covered and nothing dipped), a partial coverage,
# or an inconclusive attempt (cloud, instrument). Only detected and
# partial windows carry a measured centre into O-C refinement.
TRANSIT_OBSERVATION_STATUSES = ("detected", "not-detected", "partial", "inconclusive")
CENTRE_BEARING_STATUSES = ("detected", "partial")

# Where an ephemeris version came from: the values a candidate was
# created with, or a least-squares refinement applied over its
# observed centres. Versions are append-only; applying a refinement
# never rewrites the version it replaces.
EPHEMERIS_SOURCES = ("initial", "refinement")

MICRO_DAYS_PER_DAY = 1_000_000
MIN_PERIOD_MICRO_DAYS = 10_000  # 0.01 day: ultra-short-period floor
MAX_PERIOD_MICRO_DAYS = 36_525_000_000  # 100 years
MIN_EPOCH_MICRO_DAYS = 2_400_000_000_000  # JD 2400000, about 1858
MAX_EPOCH_MICRO_DAYS = 2_600_000_000_000  # JD 2600000, about 2405
MAX_EPOCH_UNCERTAINTY_MICRO_DAYS = 10_000_000  # ten days
MIN_DURATION_MINUTES = 1
MAX_DURATION_MINUTES = 2880  # two days: a very long-period giant
MIN_DEPTH_PPM = 1
MAX_DEPTH_PPM = 1_000_000
MAX_CYCLE_NUMBER = 10_000_000

# Prediction windows: a date range may span a decade, but one answer
# carries at most this many windows; the rest is a partial answer.
MAX_PREDICT_RANGE_DAYS = 3662
MAX_PREDICT_WINDOWS = 500
# Observability scans darkness per window, so its range and scan
# count are tighter; hitting the scan cap is likewise partial.
MAX_OBSERVABLE_RANGE_DAYS = 366
MAX_OBSERVABLE_SCAN = 2000
DEFAULT_MIN_ALTITUDE_DEG = 20.0
DEFAULT_MIN_COVERAGE_BPS = 1

# Radial velocities: milli-metres per second, signed. The bound is
# a generous stellar range; uncertainty must be positive and sane.
MAX_VELOCITY_MILLI_M_S = 1_000_000_000  # 1000 km/s
MAX_VELOCITY_UNCERTAINTY_MILLI_M_S = 10_000_000  # 10 km/s

# Lomb-Scargle grid: pure-Python O(observations * frequencies), so
# both factors and their product are capped and declared. The
# product cap is the real budget (about a second or two of trig).
MIN_PERIODOGRAM_OBSERVATIONS = 8
MAX_PERIODOGRAM_OBSERVATIONS = 5000
MAX_PERIODOGRAM_FREQUENCIES = 50_000
MAX_PERIODOGRAM_WORK = 25_000_000
DEFAULT_OVERSAMPLE = 5
MAX_OVERSAMPLE = 20
DEFAULT_TOP_PEAKS = 5
MAX_TOP_PEAKS = 20
MIN_PHASE_BINS = 2
MAX_PHASE_BINS = 50
DEFAULT_PHASE_BINS = 10

# Follow-up prioritisation score, basis points of a declared whole:
# coverage of the next observable transit, depth signal-to-noise
# saturating at SNR 10, and a status term that favours candidates
# still needing confirmation over confirmed planets.
PRIORITY_COVERAGE_WEIGHT_BPS = 4000
PRIORITY_SNR_WEIGHT_BPS = 4000
PRIORITY_SNR_SATURATION_MILLI = 10_000
PRIORITY_STATUS_WEIGHT_BPS = {"candidate": 2000, "confirmed": 1200}
PRIORITY_STATUSES = ("candidate", "confirmed")
DEFAULT_PRIORITY_HORIZON_DAYS = 30
MAX_PRIORITY_HORIZON_DAYS = 90
# Depth-SNR planning defaults when the caller states none: a dark
# site sky and a half-arcsecond pixel, matching the exposure
# calculator's usual planning figures.
DEFAULT_SKY_BRIGHTNESS = "21.5"
DEFAULT_PIXEL_SCALE = "0.5"

# Metrics headline: transit centres in the next week that are
# observable from at least one active site.
UPCOMING_TRANSIT_DAYS = 7
