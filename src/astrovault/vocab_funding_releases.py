"""Declared vocabularies: grants, agreements, releases, classification.

Funding sources, grants, budgets, expenditures, partner agreements,
in-kind contributions, and milestones, then data releases and
citizen-science classification.
"""

from __future__ import annotations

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
