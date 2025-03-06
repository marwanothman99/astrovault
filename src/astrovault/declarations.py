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


# --- Visitor programs and bookings ---
#
# A program's ``full`` status is stored but system-maintained: booking rules
# move open -> full when confirmed seats reach capacity and full -> open when
# a cancellation (after waitlist promotion) frees a seat. The manual
# transition table therefore never lists ``full`` as a target a person may
# pick; bookings are accepted while a program is open or full (waitlist).

PROGRAM_KINDS = ("public-night", "school-visit", "open-day", "lecture", "workshop", "guided-tour")
PROGRAM_STATUSES = ("draft", "open", "full", "completed", "cancelled")
PROGRAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("open", "cancelled"),
    "open": ("completed", "cancelled"),
    "full": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# Programs still taking (or waitlisting) bookings.
PROGRAM_BOOKABLE_STATUSES = ("open", "full")

BOOKING_STATUSES = ("confirmed", "waitlisted", "cancelled", "checked-in", "no-show")
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "confirmed": ("cancelled", "checked-in", "no-show"),
    "waitlisted": ("confirmed", "cancelled"),
    "cancelled": (),
    "checked-in": (),
    "no-show": (),
}
# Bookings occupying seats against program capacity.
BOOKING_SEATED_STATUSES = ("confirmed", "checked-in")


# --- Allocation credits and invoicing ---
#
# Credit balances never go negative: a debit beyond the balance is a typed
# conflict, not an overdraft. ``allocation-charge`` and its ``refund`` are
# written only by the allocation lifecycle; operators post the other kinds.

CREDIT_KINDS = ("grant", "purchase", "allocation-charge", "refund", "adjustment", "expiry")
CREDIT_MANUAL_KINDS = ("grant", "purchase", "adjustment", "expiry")

# ``overdue`` is derived (issued, past due, outstanding > 0), never stored;
# it appears in the vocabulary so list filters and reports can name it.
INVOICE_STATUSES = ("draft", "issued", "paid", "void", "overdue")
INVOICE_STORED_STATUSES = ("draft", "issued", "paid", "void")
INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("paid", "void"),
    "paid": (),
    "void": (),
}
INVOICE_LINE_KINDS = ("quantity", "minutes")
INVOICE_SOURCE_TYPES = ("allocation", "run", "program")
PAYMENT_METHODS = ("bank-transfer", "card", "cash", "credit")


# --- Actors, roles, and permission groups (strict-actor mode) ---
#
# Roles are a closed vocabulary; the matrix below is the one declaration of
# which action groups each role may perform when strict-actor mode is on.
# ``read`` covers every non-mutating command. In the default attribution-only
# mode the matrix is not consulted (see SECURITY.md).

ACTOR_ROLES = ("admin", "operator", "observer", "billing", "safety-officer")
ACTOR_STATUSES = ("active", "disabled")
ACTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("disabled",), "disabled": ("active",)}

PERMISSION_GROUPS = (
    "read",
    "registry-write",
    "scheduling",
    "safety",
    "billing",
    "import",
    "backup",
    "admin",
)

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "admin": PERMISSION_GROUPS,
    "operator": ("read", "registry-write", "scheduling", "import"),
    "observer": ("read",),
    "billing": ("read", "billing"),
    "safety-officer": ("read", "safety"),
}


# --- Reporting and analytics ---
#
# The catalogue is declared here, once: report name, what it answers, and
# the filter flags it accepts. The CLI registers one command per name and
# a guard test compares these flags against the parser, so the catalogue
# command and docs/command-reference.md cannot drift from the surface.
# Every report also accepts --from/--to (inclusive UTC dates) and
# --limit/--offset paging for its sections; those shared flags are listed
# per report as well so the catalogue is complete on its own.

REPORT_CATALOGUE: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "utilisation",
        "allocated vs scheduled/completed/weather-lost/cancelled minutes "
        "per telescope, site, and cycle",
        ("--site", "--telescope", "--cycle", "--from", "--to", "--limit", "--offset"),
    ),
    (
        "proposals",
        "submission/decision counts, acceptance and oversubscription, "
        "requested vs allocated by category and institution, review scores",
        ("--cycle", "--from", "--to", "--limit", "--offset"),
    ),
    (
        "archive",
        "data products by type, status, and location, embargoed vs public, " "and growth by month",
        ("--from", "--to", "--as-of", "--limit", "--offset"),
    ),
    (
        "billing",
        "invoiced/paid/outstanding/overdue cents, credit minutes, and "
        "visitor-program revenue by institution, month, site, and kind",
        ("--institution", "--site", "--from", "--to", "--as-of", "--limit", "--offset"),
    ),
    (
        "safety",
        "incidents, interlock engagements and engaged minutes, maintenance "
        "windows, and conditions threshold breaches",
        ("--site", "--from", "--to", "--as-of", "--limit", "--offset"),
    ),
    (
        "observers",
        "runs, minutes, and targets observed per investigator, with "
        "proposals as PI/co-I and reviews done",
        ("--institution", "--from", "--to", "--limit", "--offset"),
    ),
    ("catalogue", "list the available reports and their filters", ()),
)
REPORT_NAMES = tuple(name for name, _summary, _filters in REPORT_CATALOGUE)


# --- Astronomy and observing constraints ---
#
# Twilight levels by solar depression below the horizon. The depression
# angles live with the astronomy code (astro_bodies.TWILIGHT_DEPRESSIONS);
# this tuple is the closed vocabulary proposals store and the CLI offers.

TWILIGHT_LEVELS = ("civil", "nautical", "astronomical")


# --- Staff, shifts, swaps, handovers, and the night log ---
#
# A certification's status is derived from its dates (valid through
# ``expires_on`` inclusive, expired the day after, not-yet-valid before
# ``issued_on``), never stored. Cancelled and no-show shifts occupy
# nobody: they neither overlap nor consume rest, and they never count
# toward site coverage. Swap approval and rejection are segregated by
# mapping the audit actor onto the staff code: the deciding actor must
# differ from ``requested_by`` (see SECURITY.md).

STAFF_ROLES = (
    "operator",
    "engineer",
    "astronomer-on-duty",
    "safety-officer",
    "manager",
    "technician",
)
STAFF_STATUSES = ("active", "on-leave", "departed")
STAFF_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("on-leave", "departed"),
    "on-leave": ("active", "departed"),
    "departed": (),
}

CERTIFICATIONS = (
    "dome-operations",
    "laser-safety",
    "cryogenics",
    "electrical",
    "high-altitude",
    "first-aid",
    "instrument-specialist",
)
CERTIFICATION_STATUSES = ("valid", "expired", "not-yet-valid")

SHIFT_KINDS = ("night", "day", "maintenance", "on-call", "visitor-program")
SHIFT_STATUSES = ("scheduled", "active", "completed", "cancelled", "no-show")
SHIFT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("active", "completed", "cancelled", "no-show"),
    "active": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
    "no-show": (),
}
# Shifts that occupy their staff member (overlap, rest, coverage).
SHIFT_LIVE_STATUSES = ("scheduled", "active", "completed")

SWAP_STATUSES = ("pending", "approved", "rejected", "cancelled")
SWAP_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected", "cancelled"),
    "approved": (),
    "rejected": (),
    "cancelled": (),
}

HANDOVER_STATUSES = ("open", "closed")
HANDOVER_TRANSITIONS: dict[str, tuple[str, ...]] = {"open": ("closed",), "closed": ()}
HANDOVER_SEVERITIES = INCIDENT_SEVERITIES
HANDOVER_ITEM_STATUSES = ("open", "acknowledged", "resolved")

NIGHT_LOG_CATEGORIES = (
    "observation",
    "weather",
    "instrument",
    "safety",
    "visitor",
    "maintenance",
    "general",
)


# --- Instrument configurations, pipeline jobs, and notifications ---
#
# A configuration's version is unique per instrument and name and only
# ever increases; activating one retires the previously active
# configuration for the same instrument and kind in the same
# transaction. A pipeline job's attempt_count is the current attempt
# number (1 at creation, incremented by retry); only failed jobs with
# attempts left may retry. Notifications are an outbox: domain events
# enqueue rendered messages in the triggering transaction and an
# external mailer drains them; Astrovault itself sends nothing.

CONFIG_KINDS = ("imaging", "spectroscopy", "photometry", "polarimetry")
CONFIG_STATUSES = ("draft", "active", "retired")
CONFIG_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "retired"),
    "active": ("retired",),
    "retired": ("active",),
}

JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
JOB_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "queued": ("running", "cancelled"),
    "running": ("succeeded", "failed", "cancelled"),
    "succeeded": (),
    "failed": ("queued",),
    "cancelled": (),
}
JOB_PRIORITIES = ("critical", "high", "normal", "low")
# Queue order: most urgent first, then oldest queued_at, then code.
JOB_PRIORITY_RANK: dict[str, int] = {name: rank for rank, name in enumerate(JOB_PRIORITIES)}

NOTIFICATION_KINDS = (
    "proposal-decided",
    "allocation-awarded",
    "run-reminder",
    "incident-critical",
    "invoice-issued",
    "invoice-overdue",
    "booking-confirmed",
    "maintenance-scheduled",
    "run-interrupted",
)
NOTIFICATION_STATUSES = ("pending", "sent", "failed", "suppressed")
NOTIFICATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("sent", "failed", "suppressed"),
    "sent": (),
    "failed": ("pending",),
    "suppressed": ("pending",),
}


# --- Time Allocation Committee, long-term programs, and data rights ---
#
# A panel is scoped to one cycle and optionally one science category
# (None in storage means every category). ``overdue`` for a review
# assignment is derived (assigned and past its due date), never stored,
# like invoice overdue; it is in the vocabulary so filters can name it.
# Finalising a panel recommendation needs a quorum: at least half the
# current panel members (rounded up) have a review on record for the
# proposal. A terminated long-term program accepts no new proposal
# links; completing one likewise ends linking. Data-rights extension
# approval is segregated: the deciding actor must differ from the
# requesting actor.

PANEL_STATUSES = ("forming", "active", "dissolved")
PANEL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "forming": ("active", "dissolved"),
    "active": ("dissolved",),
    "dissolved": (),
}
PANEL_MEMBER_ROLES = ("chair", "member")

ASSIGNMENT_STATUSES = ("assigned", "completed", "declined", "overdue")
ASSIGNMENT_STORED_STATUSES = ("assigned", "completed", "declined")
ASSIGNMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "assigned": ("completed", "declined"),
    "completed": (),
    "declined": (),
}

RECOMMENDATION_STATUSES = ("draft", "final")
RECOMMENDATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("final",),
    "final": (),
}

RESEARCH_PROGRAM_STATUSES = ("active", "completed", "terminated")
RESEARCH_PROGRAM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("completed", "terminated"),
    "completed": (),
    "terminated": (),
}

EXTENSION_STATUSES = ("pending", "approved", "rejected")
EXTENSION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected"),
    "approved": (),
    "rejected": (),
}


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


# --- Grants, budgets, expenditures, and partner agreements ---
#
# Money is exact integer cents throughout. A grant's budget lines (one
# per category) may sum to at most the award total; the overhead line,
# when present, must equal the overhead basis points applied to the
# total award (round-half-even), checked on every budget write.
# Expenditures count against their category allocation only once
# approved (approved and reimbursed); recorded-but-undecided spending
# is pending and reported separately, and approval is segregated from
# recording. A partner agreement's ``expired`` status is stored only
# by an explicit status change; reads derive ``effective_status`` so
# an active agreement past its end date reports expired without a
# sweeper. A milestone's ``overdue`` is likewise derived (pending or
# submitted past its due date), never stored. In-kind verification is
# segregated from recording, like expenditure approval.

FUNDING_SOURCE_KINDS = ("government", "foundation", "industry", "internal", "in-kind")
FUNDING_SOURCE_STATUSES = ("active", "closed")
FUNDING_SOURCE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("closed",),
    "closed": ("active",),
}

GRANT_STATUSES = ("draft", "active", "completed", "terminated")
GRANT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "terminated"),
    "active": ("completed", "terminated"),
    "completed": (),
    "terminated": (),
}
# Grants that still hold budget and may take expenditures/milestones.
GRANT_LIVE_STATUSES = ("draft", "active")

BUDGET_CATEGORIES = (
    "personnel",
    "equipment",
    "travel",
    "computing",
    "operations",
    "overhead",
    "other",
)

EXPENDITURE_STATUSES = ("recorded", "approved", "rejected", "reimbursed")
EXPENDITURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "recorded": ("approved", "rejected"),
    "approved": ("reimbursed",),
    "rejected": (),
    "reimbursed": (),
}
# Expenditure statuses whose amount counts against the category cap.
EXPENDITURE_COUNTED_STATUSES = ("approved", "reimbursed")

AGREEMENT_KINDS = ("mou", "data-sharing", "facility-access", "joint-program")
AGREEMENT_STATUSES = ("draft", "active", "expired", "terminated")
AGREEMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "terminated"),
    "active": ("expired", "terminated"),
    "expired": (),
    "terminated": (),
}

INKIND_STATUSES = ("pledged", "received", "verified")
INKIND_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pledged": ("received",),
    "received": ("verified",),
    "verified": (),
}

MILESTONE_STATUSES = ("pending", "submitted", "accepted", "overdue")
MILESTONE_STORED_STATUSES = ("pending", "submitted", "accepted")
MILESTONE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("submitted",),
    "submitted": ("accepted", "pending"),
    "accepted": (),
}
# Milestones still owed; past due_on they derive as overdue.
MILESTONE_OPEN_STATUSES = ("pending", "submitted")


# --- Data releases and citizen-science classification ---
#
# A release is assembled in draft, frozen to lock its item set, then
# published once every item's embargo has passed by the publish date;
# withdrawal is possible from any live state and is terminal. The
# DOI-like identifier is validated for shape only: Astrovault records it,
# it never registers it with a DOI agency. A classification project
# declares its answer vocabulary as option rows; a subject retires
# when it has at least ``retirement_count`` classifications, reaching
# ``consensus`` only when the unique top answer's weighted share (in
# floored basis points, so rounding never manufactures consensus)
# meets the project's threshold, otherwise ``retired-no-consensus``
# for expert review. Gold-standard subjects carry a known answer used
# to measure classifier accuracy; they never change a weight by
# themselves.

RELEASE_STATUSES = ("draft", "frozen", "published", "withdrawn")
RELEASE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("frozen", "withdrawn"),
    "frozen": ("published", "withdrawn"),
    "published": ("withdrawn",),
    "withdrawn": (),
}
# Product statuses a release item may hold when it is added.
RELEASE_ITEM_PRODUCT_STATUSES = ("validated", "archived")

CLASSIFICATION_PROJECT_STATUSES = ("draft", "active", "paused", "completed")
CLASSIFICATION_PROJECT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "completed"),
    "active": ("paused", "completed"),
    "paused": ("active", "completed"),
    "completed": (),
}

SUBJECT_STATUSES = (
    "unclassified",
    "in-progress",
    "consensus",
    "retired-no-consensus",
    "expert-resolved",
)
# Subject statuses still accepting classifications.
SUBJECT_OPEN_STATUSES = ("unclassified", "in-progress")
# Subject statuses that end classification work on the subject.
SUBJECT_TERMINAL_STATUSES = ("consensus", "retired-no-consensus", "expert-resolved")
