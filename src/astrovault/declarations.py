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
