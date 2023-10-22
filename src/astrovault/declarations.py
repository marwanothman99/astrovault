"""Declared vocabularies: statuses, kinds, and allowed transitions.

One home for every closed set of values the domain accepts. Domain modules
validate against these tuples and the CLI builds its choices from them, so
help text and validation can never drift apart.
"""

from __future__ import annotations

SITE_STATUSES = ("active", "maintenance", "decommissioned")
SITE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("maintenance", "decommissioned"),
    "maintenance": ("active", "decommissioned"),
    "decommissioned": (),
}

MOUNT_TYPES = ("equatorial", "alt-azimuth", "fork", "german-equatorial", "transit")
TELESCOPE_STATUSES = ("operational", "maintenance", "offline", "decommissioned")
TELESCOPE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("maintenance", "offline", "decommissioned"),
    "maintenance": ("operational", "offline", "decommissioned"),
    "offline": ("operational", "maintenance", "decommissioned"),
    "decommissioned": (),
}

INSTRUMENT_KINDS = (
    "imager",
    "spectrograph",
    "photometer",
    "polarimeter",
    "coronagraph",
    "interferometer",
    "radio-receiver",
    "lidar",
)
INSTRUMENT_STATUSES = ("available", "mounted", "maintenance", "retired")
INSTRUMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("mounted", "maintenance", "retired"),
    "mounted": ("available", "maintenance"),
    "maintenance": ("available", "retired"),
    "retired": (),
}

INSTITUTION_STATUSES = ("active", "suspended", "closed")
INSTITUTION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}

INVESTIGATOR_ROLES = ("principal-investigator", "co-investigator", "observer", "student")
INVESTIGATOR_STATUSES = ("active", "suspended", "departed")
INVESTIGATOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "departed"),
    "suspended": ("active", "departed"),
    "departed": (),
}

# --- Observing cycles, proposals, review, and time allocation ---

CYCLE_STATUSES = ("draft", "open", "review", "closed")
CYCLE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("open", "closed"),
    "open": ("review", "closed"),
    "review": ("closed",),
    "closed": (),
}

SCIENCE_CATEGORIES = (
    "exoplanets",
    "stellar",
    "galactic",
    "extragalactic",
    "cosmology",
    "solar-system",
    "transients",
    "gravitational-waves",
)

PROPOSAL_STATUSES = ("draft", "submitted", "under_review", "accepted", "rejected", "withdrawn")
PROPOSAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("submitted", "withdrawn"),
    "submitted": ("under_review", "accepted", "rejected", "withdrawn"),
    "under_review": ("accepted", "rejected", "withdrawn"),
    "accepted": (),
    "rejected": (),
    "withdrawn": (),
}

REVIEW_RECOMMENDATIONS = ("accept", "accept-with-conditions", "revise", "reject")

ALLOCATION_STATUSES = ("awarded", "declined", "expired")
ALLOCATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "awarded": ("declined", "expired"),
    "declined": (),
    "expired": (),
}


# --- Targets and observing runs ---

TARGET_OBJECT_TYPES = (
    "star",
    "galaxy",
    "nebula",
    "cluster",
    "planet",
    "asteroid",
    "comet",
    "supernova",
    "other",
)
TARGET_STATUSES = ("active", "retired")
TARGET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("retired",),
    "retired": ("active",),
}

RUN_STATUSES = ("scheduled", "in_progress", "completed", "cancelled", "weather_lost")
RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("in_progress", "cancelled", "weather_lost"),
    "in_progress": ("completed", "cancelled", "weather_lost"),
    "completed": (),
    "cancelled": (),
    "weather_lost": (),
}

RUN_TARGET_PRIORITIES = ("critical", "high", "normal", "low")
RUN_TARGET_STATUSES = ("planned", "observed", "skipped")
RUN_TARGET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("observed", "skipped"),
    "observed": ("planned",),
    "skipped": ("planned", "observed"),
}


# --- Calibration, exposures, data products, and archive ---

CALIBRATION_KINDS = ("bias", "dark", "flat", "arc", "standard-star", "twilight-flat")
CALIBRATION_CADENCES = ("nightly", "weekly", "per-run", "on-demand")
CALIBRATION_PLAN_STATUSES = ("active", "retired")
CALIBRATION_PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("retired",),
    "retired": ("active",),
}

CALIBRATION_FRAME_STATUSES = ("captured", "accepted", "rejected")
CALIBRATION_FRAME_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "captured": ("accepted", "rejected"),
    "accepted": ("rejected",),
    "rejected": (),
}

# Filter names keep their conventional astronomical capitalisation; the
# vocabulary is closed so a typo cannot invent a bandpass.
EXPOSURE_FILTERS = ("clear", "U", "B", "V", "R", "I", "g", "r", "i", "z", "H-alpha", "OIII", "SII")
READOUT_MODES = ("slow", "fast", "windowed", "binned-2x2", "binned-3x3")
EXPOSURE_STATUSES = ("planned", "captured", "failed")
EXPOSURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("captured", "failed"),
    "captured": (),
    "failed": (),
}

PRODUCT_TYPES = ("raw", "reduced", "calibrated", "stack", "spectrum", "lightcurve", "catalogue")
PRODUCT_STATUSES = ("produced", "validated", "archived", "withdrawn")
PRODUCT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "produced": ("validated", "withdrawn"),
    "validated": ("archived", "withdrawn"),
    "archived": ("withdrawn",),
    "withdrawn": (),
}

ARCHIVE_MEDIA = ("disk", "tape", "cloud", "object-storage")
ARCHIVE_LOCATION_STATUSES = ("active", "full", "retired")
ARCHIVE_LOCATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("full", "retired"),
    "full": ("active", "retired"),
    "retired": (),
}


# --- Maintenance, safety interlocks, incidents, and conditions ---
#
# Maintenance windows, interlocks, and incidents share one asset scope: a
# site (which covers every telescope it hosts), one telescope, or one
# instrument. The scope code is validated against the matching registry
# table by the shared helper in ``safety_common``.

ASSET_SCOPES = ("site", "telescope", "instrument")

MAINTENANCE_KINDS = ("preventive", "corrective", "upgrade", "inspection", "emergency")
MAINTENANCE_STATUSES = ("planned", "active", "completed", "cancelled")
MAINTENANCE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# Windows in these statuses occupy their asset and can block scheduling.
MAINTENANCE_LIVE_STATUSES = ("planned", "active")

INTERLOCK_TYPES = (
    "wind-limit",
    "humidity-limit",
    "dome-fault",
    "drive-fault",
    "power",
    "cooling",
    "fire",
    "manual-hold",
)
INTERLOCK_STATUSES = ("engaged", "released")
INTERLOCK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "engaged": ("released",),
    "released": ("engaged",),
}

INCIDENT_SEVERITIES = ("minor", "major", "critical")
INCIDENT_STATUSES = ("open", "investigating", "resolved", "closed")
INCIDENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "resolved"),
    "investigating": ("resolved",),
    "resolved": ("investigating", "closed"),
    "closed": (),
}
# Incidents still needing operator attention, for metrics and health.
INCIDENT_OPEN_STATUSES = ("open", "investigating")
