"""Declared vocabularies: engineering and survey/transient follow-up.

Telemetry, alerts, pointing, focus, and detectors, then survey
cadence programs and transient follow-up.
"""

from __future__ import annotations

# --- Engineering: telemetry, alerts, pointing, focus, detectors ---
#
# Telemetry values and thresholds are exact integer milli-units of the
# channel's unit; a reading strictly beyond a warn/crit threshold (below
# a low threshold or above a high one) breaches, a reading exactly at a
# threshold does not. Outside the channel's valid min/max a reading is
# refused outright, never stored. A breaching reading whose quality is
# ``good`` is stored ``suspect`` (the sensor may be right, but the value
# is by definition abnormal); ``bad`` readings are stored for the record
# and never raise alerts. At most one unresolved (open or acknowledged)
# alert exists per channel and severity: a re-breach updates its
# last-seen stamp and count instead of opening a duplicate.
# Pointing coefficients and commanded/measured angles are exact integer
# micro-degrees; residuals are milli-arcseconds. Focus temperatures are
# integer tenths of a degree and FWHM integer milli-arcseconds.
# Detector gain/read-noise are milli-units, dark current micro-units.

TELEMETRY_UNITS = (
    "celsius",
    "kelvin",
    "percent",
    "volts",
    "amps",
    "watts",
    "pascals",
    "hectopascals",
    "metres-per-second",
    "arcseconds",
    "millimetres",
    "counts",
    "dimensionless",
)
TELEMETRY_CHANNEL_STATUSES = ("active", "retired")
TELEMETRY_CHANNEL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("retired",),
    "retired": ("active",),
}
TELEMETRY_QUALITIES = ("good", "suspect", "bad")
BREACH_LEVELS = ("none", "warn", "crit")

ALERT_SEVERITIES = ("warn", "crit")
ALERT_STATUSES = ("open", "acknowledged", "resolved")
ALERT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("acknowledged", "resolved"),
    "acknowledged": ("resolved",),
    "resolved": (),
}
# Alerts still needing operator attention, for dedupe/metrics/health.
ALERT_UNRESOLVED_STATUSES = ("open", "acknowledged")

POINTING_MODEL_STATUSES = ("draft", "active", "superseded")
POINTING_MODEL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "superseded"),
    "active": ("superseded",),
    "superseded": ("active",),
}
# Default pointing acceptance: RMS residual at most 5 arcseconds.
POINTING_ACCEPTANCE_RMS_MILLI_ARCSEC = 5000

DETECTOR_STATUSES = ("draft", "accepted")
DETECTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {"draft": ("accepted",), "accepted": ()}
# Default detector acceptance criteria (overridable per evaluation):
# read noise at most 10 e-, dark current at most 0.1 e-/s, linearity
# deviation at most 100 bps (1%), bad pixels at most 100 bps of the
# array when the array size is known, full well at least 10,000 e-.
DETECTOR_MAX_READ_NOISE_MILLI = 10_000
DETECTOR_MAX_DARK_CURRENT_MICRO = 100_000
DETECTOR_MAX_LINEARITY_BPS = 100
DETECTOR_MAX_BAD_PIXEL_BPS = 100
DETECTOR_MIN_FULL_WELL_ELECTRONS = 10_000


# --- Survey cadence programs and transient follow-up ---
#
# Survey field centres and transient positions are exact integer
# micro-arcseconds (see coordinates.py): decimal degrees and
# sexagesimal text both convert exactly, never through binary floats.
# Field radius and transient uncertainty are integer tenths of an
# arcminute; magnitude is integer milli-magnitudes. A survey program's
# cadence is whole hours and its visits are instants spaced exactly one
# cadence apart from the schedule anchor. Follow-up approval is
# segregated (approver != requesting actor); ``expired`` is stored only
# by the explicit expire command, while reports derive an
# ``is_expired`` flag for requested/approved requests past expiry.

SURVEY_FIELD_STATUSES = ("active", "paused", "completed")
SURVEY_FIELD_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("paused", "completed"),
    "paused": ("active", "completed"),
    "completed": (),
}
# Field priority is an integer rank, 1 (highest) to 5 (lowest).
SURVEY_FIELD_PRIORITY_MIN = 1
SURVEY_FIELD_PRIORITY_MAX = 5

SURVEY_PROGRAM_STATUSES = ("draft", "active", "paused", "completed", "cancelled")
SURVEY_PROGRAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "cancelled"),
    "active": ("paused", "completed", "cancelled"),
    "paused": ("active", "completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}

SURVEY_VISIT_STATUSES = ("scheduled", "completed", "missed", "weather-lost", "cancelled")
SURVEY_VISIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("completed", "missed", "weather-lost", "cancelled"),
    "completed": (),
    "missed": ("scheduled", "cancelled"),
    "weather-lost": ("scheduled", "cancelled"),
    "cancelled": ("scheduled",),
}

TRANSIENT_SOURCES = (
    "gravitational-wave",
    "gamma-ray-burst",
    "supernova",
    "asteroid",
    "neutrino",
    "manual",
    "other",
)
TRANSIENT_STATUSES = ("new", "triaged", "following", "closed", "rejected")
TRANSIENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "new": ("triaged", "closed", "rejected"),
    "triaged": ("following", "closed", "rejected"),
    "following": ("triaged", "closed"),
    "closed": (),
    "rejected": (),
}
TRANSIENT_OPEN_STATUSES = ("new", "triaged", "following")
TRANSIENT_CLASSIFICATIONS = (
    "unclassified",
    "supernova",
    "kilonova",
    "gamma-ray-burst",
    "asteroid",
    "comet",
    "variable-star",
    "other",
)

FOLLOWUP_STATUSES = (
    "requested",
    "approved",
    "scheduled",
    "completed",
    "declined",
    "expired",
)
FOLLOWUP_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "declined", "expired"),
    "approved": ("scheduled", "expired"),
    "scheduled": ("completed",),
    "completed": (),
    "declined": (),
    "expired": (),
}
# Follow-ups whose ToO expiry still matters (derived is_expired flag).
FOLLOWUP_EXPIRABLE_STATUSES = ("requested", "approved")
