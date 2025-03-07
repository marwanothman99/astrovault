"""Declared vocabularies: registry, proposals, runs, data, and archive.

One home for the closed value sets of the core registry (sites,
telescopes, instruments, people), observing cycles and proposals,
targets and runs, and calibration, exposures, products, and the
archive. Domain modules validate against these tuples and the CLI
builds its choices from them, so help text and validation cannot
drift apart. Later subsystems declare their vocabularies in the
sibling ``declarations_*`` modules, split at subsystem seams so no
module grows without bound.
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
TARGET_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ("active",)}

# ``interrupted`` (migration 13) is a target-of-opportunity override: an
# approved transient follow-up cut a scheduled/in-progress run short. It
# is terminal, consumes its recorded actual minutes against the
# allocation (like ``completed``), and frees the rest of its window for
# overlap purposes (like ``cancelled``) so the follow-up can book there.
# Only the follow-up interrupt command may move a run there; there is no
# generic run status command. ``observing_runs.status`` has never had a
# CHECK constraint, so the vocabulary widening needs no table rebuild.
RUN_STATUSES = (
    "scheduled",
    "in_progress",
    "completed",
    "cancelled",
    "weather_lost",
    "interrupted",
)
RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("in_progress", "cancelled", "weather_lost", "interrupted"),
    "in_progress": ("completed", "cancelled", "weather_lost", "interrupted"),
    "completed": (),
    "cancelled": (),
    "weather_lost": (),
    "interrupted": (),
}
RUN_TERMINAL_STATUSES = ("completed", "cancelled", "weather_lost", "interrupted")
# Runs holding their telescope/instrument/observer slot against overlap.
RUN_BLOCKING_STATUSES = ("scheduled", "in_progress", "completed", "weather_lost")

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
