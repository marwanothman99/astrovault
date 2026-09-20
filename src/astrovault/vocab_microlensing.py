"""Declared vocabularies: alert streams, packets, microlensing.

An alert stream is one declared feed of sky alerts: a survey,
broker, manual entry desk, or satellite pipeline, arriving as
JSON-lines or CSV. Its filter rules are declared on the stream
row (minimum score, magnitude window, minimum absolute galactic
latitude, declination window) so triage is deterministic and
replayable: the same packet against the same rules always earns
the same reason codes. ``auto_promote`` is the operator's
standing instruction to turn a passing packet into a transient
event in the ingest transaction; without it a packet waits as
``new`` for a human triage decision.

Packets are never silently dropped. A packet whose external id
already arrived on the same stream, or whose position and
received time fall inside the stream's dedupe radius and window
of an earlier live packet, is stored with status ``duplicate``
and a pointer to the packet it duplicates, so the feed's
behaviour stays auditable. Scores are integer basis points,
magnitudes integer milli-magnitudes, positions integer
micro-arcseconds; the raw payload is hashed (SHA-256) in full
and stored truncated, because the hash is the identity check
and the stored text is only a debugging excerpt.

A microlensing event states the point-lens point-source model
in exact integers: peak epoch ``t0`` in micro-days of Modified
Julian Date, impact parameter ``u0`` in micro-units of the
Einstein radius, Einstein time ``tE`` in milli-days, source
magnitude in milli-magnitudes, and blend fraction in basis
points of the total baseline flux. Magnification is
``A(u) = (u^2 + 2) / (u * sqrt(u^2 + 4))`` with
``u(t) = sqrt(u0^2 + ((t - t0) / tE)^2)``; the observed flux
factor over the source alone is ``A + b / (1 - b)`` for blend
fraction ``b``, so a fully blended event (``b = 1``) is refused
rather than dividing by zero. Trigonometry and logarithms are
float at the reporting boundary, honestly, and round to the
stored integer units there.
Bounds are declarations, not observations
-----------------------------------------
Every numeric bound here is a refusal boundary chosen before
the data arrives: a score above ten thousand basis points or
a blend at one hundred percent is not an extreme event, it is
a malformed statement, and refusing it at the boundary keeps
the model arithmetic free of defensive branches. The blend
cap stops one basis point short of total because the flux
formula divides by the unblended share; a fully blended
"source" would be a constant star wearing a microlensing
label. Lifecycle transitions are declared beside the status
vocabularies so the CLI choices, the schema checks, and the
domain refusals all read from one statement of the rules.
"""

from __future__ import annotations

STREAM_SOURCES = ("survey", "broker", "manual", "satellite")
STREAM_FORMATS = ("json-lines", "csv")
STREAM_STATUSES = ("active", "paused", "retired")
# A retired stream re-enters through paused, so reactivation is
# a deliberate two-step act, never a single status flip.
STREAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("paused", "retired"),
    "paused": ("active", "retired"),
    "retired": ("paused",),
}

PACKET_STATUSES = ("new", "triaged", "promoted", "rejected", "duplicate")
DUPLICATE_KINDS = ("external-id", "position")

# Deterministic triage reason codes, in evaluation order. A
# packet passing every declared rule carries no reasons.
REASON_SCORE_BELOW_MIN = "score_below_min"
REASON_MAGNITUDE_MISSING = "magnitude_missing"
REASON_MAGNITUDE_BELOW_MIN = "magnitude_below_min"
REASON_MAGNITUDE_ABOVE_MAX = "magnitude_above_max"
REASON_GALACTIC_LATITUDE_BELOW_MIN = "galactic_latitude_below_min"
REASON_DECLINATION_BELOW_MIN = "declination_below_min"
REASON_DECLINATION_ABOVE_MAX = "declination_above_max"
REASON_MANUAL_REJECTION = "manual_rejection"

EVENT_STATUSES = ("ongoing", "peak-passed", "completed", "false-alarm")
EVENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "ongoing": ("peak-passed", "completed", "false-alarm"),
    "peak-passed": ("completed", "false-alarm"),
    "completed": (),
    # A false alarm may be reinstated when new data revives it.
    "false-alarm": ("ongoing",),
}

MIN_DEDUPE_WINDOW_HOURS = 1
MAX_DEDUPE_WINDOW_HOURS = 8_760
DEFAULT_DEDUPE_WINDOW_HOURS = 24
MIN_DEDUPE_RADIUS_ARCSEC = 1
MAX_DEDUPE_RADIUS_ARCSEC = 3_600
DEFAULT_DEDUPE_RADIUS_ARCSEC = 120
MIN_SCORE_BPS = 0
MAX_SCORE_BPS = 10_000
MIN_MAGNITUDE_MILLI = -10_000
MAX_MAGNITUDE_MILLI = 40_000
MIN_GALACTIC_LATITUDE_MIN_MILLI_DEG = 0
MAX_GALACTIC_LATITUDE_MIN_MILLI_DEG = 90_000
MAX_PAYLOAD_STORED_CHARS = 2_000
MAX_EXTERNAL_ID_CHARS = 200
MAX_CLASSIFICATION_CHARS = 100

# t0 is Modified Julian Date in micro-days: MJD 0 is
# 1858-11-17T00:00Z, and the cap is roughly the year 2400.
MIN_T0_MICRO_DAY = 0
MAX_T0_MICRO_DAY = 200_000_000_000
# u0 below 0.001 would claim a peak magnification above ~1000,
# which no alert packet substantiates; above 2 the peak is
# under 6% and the event is not a microlensing candidate.
MIN_U0_MICRO = 1_000
MAX_U0_MICRO = 2_000_000
MIN_TE_MILLI_DAYS = 100
MAX_TE_MILLI_DAYS = 1_000_000
MIN_BLEND_BPS = 0
MAX_BLEND_BPS = 9_999

# Residual anomaly: |observed - predicted| beyond five stated
# uncertainties, compared in exact integer arithmetic.
ANOMALY_SIGMA = 5
# Refit needs more points than the three fitted parameters
# plus margin before a search result means anything.
MIN_REFIT_POINTS = 5
MAX_ANALYSIS_POINTS = 5_000
