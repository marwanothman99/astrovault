"""Declared vocabularies: staff, pipeline, notifications, and the TAC.

Staff, shifts, swaps, handovers, and the night log; instrument
configurations, pipeline jobs, and notifications; and the Time
Allocation Committee, long-term programs, and data rights.
"""

from __future__ import annotations

from astrovault.declarations_operations import INCIDENT_SEVERITIES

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
