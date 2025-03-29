"""Declared vocabularies: safety, visitors, billing, actors, reporting.

Maintenance, interlocks, incidents, visitor programs and bookings,
allocation credits and invoicing, actor roles and the permission
matrix, the report catalogue, and twilight levels. See
``declarations_registry`` for the core registry vocabularies.
"""

from __future__ import annotations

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
