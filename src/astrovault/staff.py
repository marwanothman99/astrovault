"""Staff members and their dated certifications.

Staff are the people who operate the network (distinct from investigators,
who propose for time, and from audit actors, who are identities recorded
on mutations). Each member carries exact-integer working limits: a shift
may last at most ``max_shift_minutes`` and consecutive shifts need at
least ``min_rest_minutes`` between them; ``shifts`` enforces both.

A certification is valid from ``issued_on`` through ``expires_on``
inclusive and expired the day after; its status is derived from the date
in question, never stored, so an expired certification blocks any
assignment that requires it without a nightly status sweep. Renewals are
new rows, keeping the history of what was held when.
"""

from __future__ import annotations

from datetime import date

from astrovault import registry_common as rc
from astrovault.declarations_coordination import (
    CERTIFICATIONS,
    STAFF_ROLES,
    STAFF_STATUSES,
    STAFF_TRANSITIONS,
)
from astrovault.errors import conflict, refuse
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    parse_date,
    utc_now,
)
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    optional_code,
    require_actor_code,
    require_choice,
    require_code,
    require_email,
    require_text,
)

MIN_SHIFT_MINUTES = 30
MAX_SHIFT_MINUTES = 24 * 60
MAX_REST_MINUTES = 48 * 60
DEFAULT_MAX_SHIFT_MINUTES = 12 * 60
DEFAULT_MIN_REST_MINUTES = 8 * 60


_insert = inserter("staff_members", "staff_member", unique_email=True)


def create_staff_member(
    store: Store,
    *,
    actor: str,
    code: str,
    full_name: str,
    email: str,
    staff_role: str,
    home_site_code: str | None = None,
    max_shift_minutes: int = DEFAULT_MAX_SHIFT_MINUTES,
    min_rest_minutes: int = DEFAULT_MIN_REST_MINUTES,
) -> Row:
    actor, code = require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        full_name=require_text(full_name, "full_name", max_length=200),
        email=require_email(email),
        staff_role=require_choice(staff_role, STAFF_ROLES, "staff_role"),
        home_site_code=optional_code(home_site_code, "home_site_code"),
        max_shift_minutes=require_int(
            max_shift_minutes,
            "max_shift_minutes",
            minimum=MIN_SHIFT_MINUTES,
            maximum=MAX_SHIFT_MINUTES,
        ),
        min_rest_minutes=require_int(
            min_rest_minutes, "min_rest_minutes", minimum=0, maximum=MAX_REST_MINUTES
        ),
    )
    with store.transaction():
        if values["home_site_code"] is not None:
            site = store.fetch("sites", str(values["home_site_code"]), "site")
            if site["status"] == "decommissioned":
                raise conflict(
                    "home_site_decommissioned",
                    f"site {site['code']} is decommissioned and cannot be a home site",
                )
        return _insert(
            store,
            values,
            actor,
            staff_role=values["staff_role"],
            home_site=values["home_site_code"],
        )


def _guard_no_live_shifts(store: Store, member: Row, status: str) -> None:
    """On-leave/departed staff must not still hold scheduled or active shifts."""
    if status == "active":
        return
    clash = store.query_one(
        "SELECT code FROM shifts WHERE staff_code = ? "
        "AND status IN ('scheduled', 'active') ORDER BY starts_at LIMIT 1",
        (member["code"],),
    )
    if clash is not None:
        raise conflict(
            "staff_has_live_shifts",
            f"staff member {member['code']} still holds shift {clash['code']}; "
            f"reassign or cancel it before moving to {status}",
        )


get_staff_member, list_staff_members, set_staff_status = entity_shapes(
    "staff_members",
    "staff_member",
    STAFF_STATUSES,
    STAFF_TRANSITIONS,
    ("code", "full_name", "email"),
    filters=(("staff_role", STAFF_ROLES), ("home_site_code", None)),
    guard=_guard_no_live_shifts,
)


def require_active_staff(store: Store, staff_code: str) -> Row:
    """Fetch a staff member who may take work, or refuse with the reason."""
    member = store.fetch("staff_members", staff_code, "staff_member")
    if member["status"] != "active":
        raise conflict(
            "staff_not_active",
            f"staff member {staff_code} is {member['status']}; only active staff take assignments",
        )
    return member


def certification_status(row: Row, as_of: date) -> str:
    """Derived status of one certification row on a date (inclusive expiry)."""
    if as_of < parse_date(str(row["issued_on"]), "issued_on"):
        return "not-yet-valid"
    if as_of > parse_date(str(row["expires_on"]), "expires_on"):
        return "expired"
    return "valid"


def enrich_certification(row: Row, as_of: date) -> Row:
    row["certification_status"] = certification_status(row, as_of)
    row["days_until_expiry"] = (parse_date(str(row["expires_on"]), "expires_on") - as_of).days
    return row


def add_certification(
    store: Store,
    *,
    actor: str,
    staff_code: str,
    certification: str,
    issued_on: str,
    expires_on: str,
) -> Row:
    actor, staff_code = require_actor_code(actor, staff_code, "staff_code")
    certification = require_choice(certification, CERTIFICATIONS, "certification")
    issued = parse_date(issued_on, "issued_on")
    expires = parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise refuse(
            "certification_window_invalid", f"expires_on {expires} must be after issued_on {issued}"
        )
    with store.transaction():
        member = store.fetch("staff_members", staff_code, "staff_member")
        if member["status"] == "departed":
            raise conflict(
                "staff_not_active",
                f"staff member {staff_code} has departed; certifications are not renewed",
            )
        duplicate = store.query_one(
            "SELECT id FROM staff_certifications WHERE staff_code = ? "
            "AND certification = ? AND issued_on = ?",
            (staff_code, certification, issued.isoformat()),
        )
        if duplicate is not None:
            raise conflict(
                "certification_exists",
                f"{staff_code} already holds a {certification} certification "
                f"issued {issued} (id {duplicate['id']})",
            )
        row_id = rc.insert_row(
            store,
            "staff_certifications",
            {
                "staff_code": staff_code,
                "certification": certification,
                "issued_on": issued.isoformat(),
                "expires_on": expires.isoformat(),
            },
        )
        store.audit(
            actor,
            "staff_certification.create",
            "staff_member",
            staff_code,
            certification=certification,
            expires_on=expires.isoformat(),
        )
        row = rc.fetch_by_id(store, "staff_certifications", row_id, "staff_certification")
        return enrich_certification(row, utc_now().date())


def list_certifications(
    store: Store, staff_code: str, *, as_of: str | None = None, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    staff_code = require_code(staff_code, "staff_code")
    store.fetch("staff_members", staff_code, "staff_member")
    on = parse_date(as_of, "as_of") if as_of else utc_now().date()
    rows, total = rc.paged_rows(
        store,
        select="*",
        from_sql="FROM staff_certifications",
        where="WHERE staff_code = :staff",
        params={"staff": staff_code},
        order_by="certification, issued_on, id",
        page=(limit, offset),
    )
    return [enrich_certification(row, on) for row in rows], total


def require_certification(
    store: Store, staff_code: str, certification: str, on_dates: tuple[date, ...]
) -> None:
    """Refuse unless one certification covers every date in ``on_dates``.

    The refusal distinguishes never-held, expired, and not-yet-valid so an
    operator knows whether to book training, a renewal, or a later shift.
    """
    rows = store.query(
        "SELECT issued_on, expires_on FROM staff_certifications "
        "WHERE staff_code = ? AND certification = ? ORDER BY issued_on",
        (staff_code, certification),
    )
    if not rows:
        raise conflict(
            "certification_missing",
            f"staff member {staff_code} holds no {certification} certification",
        )
    for row in rows:
        issued = parse_date(str(row["issued_on"]), "issued_on")
        expires = parse_date(str(row["expires_on"]), "expires_on")
        if all(issued <= on <= expires for on in on_dates):
            return
    latest_expiry = max(str(row["expires_on"]) for row in rows)
    earliest_issue = min(str(row["issued_on"]) for row in rows)
    if all(on.isoformat() > latest_expiry for on in on_dates):
        raise conflict(
            "certification_expired",
            f"{staff_code}'s {certification} certification expired on {latest_expiry}; "
            f"it does not cover {min(on_dates)}",
        )
    if all(on.isoformat() < earliest_issue for on in on_dates):
        raise conflict(
            "certification_not_yet_valid",
            f"{staff_code}'s {certification} certification is not valid until {earliest_issue}",
        )
    raise conflict(
        "certification_expired",
        f"no single {certification} certification held by {staff_code} covers "
        f"{min(on_dates)} to {max(on_dates)}",
    )
