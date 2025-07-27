"""Declared vocabularies: publications, acknowledgements, impact.

A publication is the scholarly record of work the network enabled. Its
kind says where the work appeared (a journal article is not a preprint
is not a thesis, and impact reports that blend them mislead), and its
status walks the editorial lifecycle with a date recorded at every
stage, so time-to-publication is measured from stored facts rather
than reconstructed from memory. ``journal`` is the venue text for
every kind — journal name, proceedings title, university for a
thesis, publisher for a book chapter — because the column answers
"where did it appear" uniformly while ``kind`` says what sort of
venue that is.

Identifiers are shape-validated and recorded, never resolved: a DOI
is the bare ``10.<registrant>/<suffix>`` spelling (see
``validation_text.optional_doi``) and an arXiv identifier is either
the modern ``YYMM.NNNNN`` form (optional version suffix) or a legacy
archive form such as ``astro-ph/9901234``. Both are unique across
publications when present, because two records claiming one DOI is a
duplicate record, not two publications.

Citation counts only move through dated snapshots naming their
source: counts from different indexes disagree, so the source is
part of the fact, and a count that falls is a correction that must
say why (a merged record, a retracted citing paper) rather than a
silent edit. The stored ``citation_count`` is the latest snapshot,
kept on the publication row for set-based totals.

Authorship order is explicit and unique per publication. Multiple
corresponding authors are allowed and recorded as such: co-corresponding
authorship is ordinary practice, and forcing exactly one would make
the record lie about papers that declare two. An author is either a
registered investigator or an external name, never both and never
neither, with an optional affiliation institution (defaulting to the
investigator's own institution when the author is registered).

Impact figures use exact integer arithmetic: fractions are floored
basis points, medians are reported doubled (``median_x2``) so an
even-count median of 4 and 5 citations is the exact integer 9 rather
than a float, and time-to-publication is whole calendar months with
the clamped-anniversary rule shared with the rest of the system
(31 January plus one month is 28 February). A publication counts as
impact-bearing once accepted; drafts and submitted manuscripts are
pipeline, not impact, and the reports say which they counted.
"""

from __future__ import annotations

PUBLICATION_KINDS = (
    "journal-article",
    "conference-proceeding",
    "preprint",
    "thesis",
    "book-chapter",
    "report",
)

PUBLICATION_STATUSES = (
    "draft",
    "submitted",
    "in-review",
    "accepted",
    "published",
    "rejected",
    "withdrawn",
)

# The editorial lifecycle. Acceptance may skip a recorded review round
# (submitted -> accepted) because some venues decide without one, but
# publication always passes through acceptance. A rejected manuscript
# may be resubmitted (rejected -> submitted, stage dates reset) or
# returned to draft; a withdrawn one may return to draft. Withdrawal
# is possible from every live stage, including published (a retraction
# is recorded as a withdrawal with its date and reason).
PUBLICATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("submitted", "withdrawn"),
    "submitted": ("in-review", "accepted", "rejected", "withdrawn"),
    "in-review": ("accepted", "rejected", "withdrawn"),
    "accepted": ("published", "withdrawn"),
    "published": ("withdrawn",),
    "rejected": ("draft", "submitted", "withdrawn"),
    "withdrawn": ("draft",),
}

# Stage date column per status: entering a status stamps its column.
PUBLICATION_STAGE_COLUMNS = {
    "draft": "drafted_on",
    "submitted": "submitted_on",
    "in-review": "review_started_on",
    "accepted": "accepted_on",
    "published": "published_on",
    "rejected": "rejected_on",
    "withdrawn": "withdrawn_on",
}

# Statuses whose publications count as impact and enter the
# bibliography export.
IMPACT_STATUSES = ("accepted", "published")

CITATION_SOURCES = (
    "ads",
    "scopus",
    "web-of-science",
    "google-scholar",
    "publisher",
    "manual",
    "other",
)

# Publication years: the network's record may reach back to historical
# papers citing the facility, and a year far in the future is a typo.
MIN_PUBLICATION_YEAR = 1900
MAX_PUBLICATION_YEAR = 2100
MAX_CITATION_COUNT = 10_000_000
MAX_AUTHOR_ORDER = 10_000

# Link kinds: publication -> (link table, target table, target label,
# target column). One declaration drives link/unlink, the links
# report, and acknowledgement generation.
PUBLICATION_LINKS = {
    "proposal": ("publication_proposals", "proposals", "proposal", "proposal_code"),
    "product": ("publication_products", "data_products", "product", "product_code"),
    "release": ("publication_releases", "data_releases", "release", "release_code"),
    "grant": ("publication_grants", "grants", "grant", "grant_code"),
}

# The default acknowledgement template. Placeholders are filled
# deterministically from linked records; a template may use any subset
# of {publication}, {title}, {proposals}, {grants}, {facilities}, and
# {telescopes}. Missing links render as "none recorded" and warn.
DEFAULT_ACKNOWLEDGEMENT_TEMPLATE = (
    "This work is based on observations obtained with {facilities} "
    "({telescopes}) under proposal(s) {proposals}. "
    "Support from grant(s) {grants} is gratefully acknowledged."
)

# An allocation with no impact-bearing publication this many whole
# calendar months after its award is reported as unpublished by
# default: three years is the network's publication horizon.
DEFAULT_UNPUBLISHED_MONTHS = 36
MAX_UNPUBLISHED_MONTHS = 600
