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
from astrovault import validation as v
from astrovault.declarations import (
    CERTIFICATIONS,
    STAFF_ROLES,
    STAFF_STATUSES,
    STAFF_TRANSITIONS,
)
from astrovault.errors import ConflictError, ValidationError
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store

MIN_SHIFT_MINUTES = 30
MAX_SHIFT_MINUTES = 24 * 60
MAX_REST_MINUTES = 48 * 60
DEFAULT_MAX_SHIFT_MINUTES = 12 * 60
DEFAULT_MIN_REST_MINUTES = 8 * 60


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
    actor, code = v.require_actor_code(actor, code)
    values: dict[str, object] = {
        "code": code,
        "full_name": v.require_text(full_name, "full_name", max_length=200),
        "email": v.require_email(email),
        "staff_role": v.require_choice(staff_role, STAFF_ROLES, "staff_role"),
        "home_site_code": v.optional_code(home_site_code, "home_site_code"),
        "status": "active",
        "max_shift_minutes": v.require_int(
            max_shift_minutes,
            "max_shift_minutes",
            minimum=MIN_SHIFT_MINUTES,
            maximum=MAX_SHIFT_MINUTES,
        ),
        "min_rest_minutes": v.require_int(
            min_rest_minutes, "min_rest_minutes", minimum=0, maximum=MAX_REST_MINUTES
        ),
    }
    with store.transaction():
        rc.ensure_absent(store, "staff_members", code, "staff_member")
        if values["home_site_code"] is not None:
            site = store.fetch("sites", str(values["home_site_code"]), "site")
            if site["status"] == "decommissioned":
                raise ConflictError(
                    f"site {site['code']} is decommissioned and cannot be a home site",
                    code="home_site_decommissioned",
                )
        return insert_audited(
            store,
            "staff_members",
            "staff_member",
            values,
            actor=actor,
            detail={"staff_role": values["staff_role"], "home_site": values["home_site_code"]},
            unique_email=True,
        )


get_staff_member = getter("staff_members", "staff_member")

list_staff_members = lister(
    "staff_members",
    STAFF_STATUSES,
    ("code", "full_name", "email"),
    filters=(("staff_role", STAFF_ROLES), ("home_site_code", None)),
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
        raise ConflictError(
            f"staff member {member['code']} still holds shift {clash['code']}; "
            f"reassign or cancel it before moving to {status}",
            code="staff_has_live_shifts",
        )


set_staff_status = status_setter(
    "staff_members", "staff_member", STAFF_STATUSES, STAFF_TRANSITIONS, guard=_guard_no_live_shifts
)


def require_active_staff(store: Store, staff_code: str) -> Row:
    """Fetch a staff member who may take work, or refuse with the reason."""
    member = store.fetch("staff_members", staff_code, "staff_member")
    if member["status"] != "active":
        raise ConflictError(
            f"staff member {staff_code} is {member['status']}; only active staff take assignments",
            code="staff_not_active",
        )
    return member


def certification_status(row: Row, as_of: date) -> str:
    """Derived status of one certification row on a date (inclusive expiry)."""
    if as_of < v.parse_date(str(row["issued_on"]), "issued_on"):
        return "not-yet-valid"
    if as_of > v.parse_date(str(row["expires_on"]), "expires_on"):
        return "expired"
    return "valid"


def _enrich_certification(row: Row, as_of: date) -> Row:
    row["certification_status"] = certification_status(row, as_of)
    row["days_until_expiry"] = (v.parse_date(str(row["expires_on"]), "expires_on") - as_of).days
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
    actor = v.require_actor(actor)
    staff_code = v.require_code(staff_code, "staff_code")
    certification = v.require_choice(certification, CERTIFICATIONS, "certification")
    issued = v.parse_date(issued_on, "issued_on")
    expires = v.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            f"expires_on {expires} must be after issued_on {issued}",
            code="certification_window_invalid",
        )
    with store.transaction():
        member = store.fetch("staff_members", staff_code, "staff_member")
        if member["status"] == "departed":
            raise ConflictError(
                f"staff member {staff_code} has departed; certifications are not renewed",
                code="staff_not_active",
            )
        duplicate = store.query_one(
            "SELECT id FROM staff_certifications WHERE staff_code = ? "
            "AND certification = ? AND issued_on = ?",
            (staff_code, certification, issued.isoformat()),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{staff_code} already holds a {certification} certification "
                f"issued {issued} (id {duplicate['id']})",
                code="certification_exists",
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
            {"certification": certification, "expires_on": expires.isoformat()},
        )
        row = rc.fetch_by_id(store, "staff_certifications", row_id, "staff_certification")
        return _enrich_certification(row, v.utc_now().date())


def list_certifications(
    store: Store,
    staff_code: str,
    *,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    staff_code = v.require_code(staff_code, "staff_code")
    store.fetch("staff_members", staff_code, "staff_member")
    on = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    rows, total = rc.paged_rows(
        store,
        select="*",
        from_sql="FROM staff_certifications",
        where="WHERE staff_code = :staff",
        params={"staff": staff_code},
        order_by="certification, issued_on, id",
        limit=limit,
        offset=offset,
    )
    return [_enrich_certification(row, on) for row in rows], total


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
        raise ConflictError(
            f"staff member {staff_code} holds no {certification} certification",
            code="certification_missing",
        )
    for row in rows:
        issued = v.parse_date(str(row["issued_on"]), "issued_on")
        expires = v.parse_date(str(row["expires_on"]), "expires_on")
        if all(issued <= on <= expires for on in on_dates):
            return
    latest_expiry = max(str(row["expires_on"]) for row in rows)
    earliest_issue = min(str(row["issued_on"]) for row in rows)
    if all(on.isoformat() > latest_expiry for on in on_dates):
        raise ConflictError(
            f"{staff_code}'s {certification} certification expired on {latest_expiry}; "
            f"it does not cover {min(on_dates)}",
            code="certification_expired",
        )
    if all(on.isoformat() < earliest_issue for on in on_dates):
        raise ConflictError(
            f"{staff_code}'s {certification} certification is not valid until {earliest_issue}",
            code="certification_not_yet_valid",
        )
    raise ConflictError(
        f"no single {certification} certification held by {staff_code} covers "
        f"{min(on_dates)} to {max(on_dates)}",
        code="certification_expired",
    )
