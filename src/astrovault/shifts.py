"""Shifts: who works where, when, under exact rest and length limits.

Rules, all re-read inside the write transaction:

- The staff member must be active and the site live; the shift may last
  at most the member's ``max_shift_minutes``.
- No overlap with another live shift (scheduled/active/completed) for the
  same member; cancelled and no-show shifts occupy nobody.
- Rest: the gap to the nearest live shift on either side must be at
  least ``min_rest_minutes``. A gap of exactly the minimum is allowed;
  one minute less is refused, naming the neighbouring shift.
- A required certification must cover both the shift's start and end
  dates, so a certificate expiring mid-shift does not qualify.

Site coverage (``staffing``) compares rostered staff against configured
minimums; understaffing there is a partial answer, not an error.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import registry_common as rc
from astrovault import staff as staff_domain
from astrovault import validation as v
from astrovault.declarations import (
    CERTIFICATIONS,
    SHIFT_KINDS,
    SHIFT_LIVE_STATUSES,
    SHIFT_STATUSES,
    SHIFT_TRANSITIONS,
)
from astrovault.errors import ConflictError, NotFoundError
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store

_LIVE_SQL = ", ".join(f"'{status}'" for status in SHIFT_LIVE_STATUSES)


def _enrich(row: Row) -> Row:
    starts = v.parse_datetime(str(row["starts_at"]), "starts_at")
    ends = v.parse_datetime(str(row["ends_at"]), "ends_at")
    row["duration_minutes"] = int((ends - starts).total_seconds()) // 60
    return row


def check_staff_availability(
    store: Store,
    member: Row,
    starts: datetime,
    ends: datetime,
    *,
    exclude_shift_code: str | None = None,
) -> None:
    """Overlap and rest rules for one member against a proposed window.

    Shared by shift creation and swap approval (which excludes the shift
    being reassigned). Only the nearest live neighbour on each side can
    violate rest — farther shifts have strictly larger gaps — so two
    bounded queries settle it inside the caller's transaction.
    """
    staff_code = str(member["code"])
    starts_text, ends_text = v.format_datetime(starts), v.format_datetime(ends)
    clash = store.query_one(
        f"SELECT code, starts_at, ends_at FROM shifts WHERE staff_code = ? "  # noqa: S608
        f"AND status IN ({_LIVE_SQL}) AND starts_at < ? AND ends_at > ? "
        "AND (? IS NULL OR code != ?) ORDER BY starts_at LIMIT 1",
        (staff_code, ends_text, starts_text, exclude_shift_code, exclude_shift_code),
    )
    if clash is not None:
        raise ConflictError(
            f"staff member {staff_code} already has shift {clash['code']} "
            f"({clash['starts_at']} to {clash['ends_at']}) overlapping this window",
            code="shift_overlap",
        )
    min_rest = int(member["min_rest_minutes"])
    if min_rest == 0:
        return
    neighbours = (
        store.query_one(
            f"SELECT code, ends_at AS edge FROM shifts WHERE staff_code = ? "  # noqa: S608
            f"AND status IN ({_LIVE_SQL}) AND ends_at <= ? "
            "AND (? IS NULL OR code != ?) ORDER BY ends_at DESC LIMIT 1",
            (staff_code, starts_text, exclude_shift_code, exclude_shift_code),
        ),
        store.query_one(
            f"SELECT code, starts_at AS edge FROM shifts WHERE staff_code = ? "  # noqa: S608
            f"AND status IN ({_LIVE_SQL}) AND starts_at >= ? "
            "AND (? IS NULL OR code != ?) ORDER BY starts_at LIMIT 1",
            (staff_code, ends_text, exclude_shift_code, exclude_shift_code),
        ),
    )
    for neighbour, gap in (
        (neighbours[0], starts - _edge(neighbours[0], starts)),
        (neighbours[1], _edge(neighbours[1], ends) - ends),
    ):
        if neighbour is None:
            continue
        gap_minutes = int(gap.total_seconds()) // 60
        if gap_minutes < min_rest:
            raise ConflictError(
                f"shift would leave {staff_code} only {gap_minutes} minutes of rest "
                f"beside shift {neighbour['code']}; minimum is {min_rest} minutes",
                code="shift_rest_violation",
            )


def _edge(row: Row | None, fallback: datetime) -> datetime:
    return v.parse_datetime(str(row["edge"]), "edge") if row else fallback


def check_shift_eligibility(
    store: Store,
    member: Row,
    *,
    starts: datetime,
    ends: datetime,
    minutes: int,
    required_certification: str | None,
    exclude_shift_code: str | None = None,
) -> None:
    """Length, certification, overlap, and rest for one assignment."""
    if minutes > int(member["max_shift_minutes"]):
        raise ConflictError(
            f"shift of {minutes} minutes exceeds {member['code']}'s maximum "
            f"shift length of {member['max_shift_minutes']} minutes",
            code="shift_exceeds_max_minutes",
        )
    if required_certification is not None:
        staff_domain.require_certification(
            store,
            str(member["code"]),
            required_certification,
            (starts.date(), ends.date()),
        )
    check_staff_availability(store, member, starts, ends, exclude_shift_code=exclude_shift_code)


def _require_rosterable(
    store: Store,
    site_code: str,
    staff_code: str,
    starts: datetime,
    ends: datetime,
    minutes: int,
    required_certification: str | None,
) -> Row:
    """Live site, active member, and full eligibility for one assignment."""
    site = store.fetch("sites", site_code, "site")
    if site["status"] == "decommissioned":
        raise ConflictError(
            f"site {site_code} is decommissioned; no shifts are rostered there",
            code="site_decommissioned",
        )
    member = staff_domain.require_active_staff(store, staff_code)
    check_shift_eligibility(
        store,
        member,
        starts=starts,
        ends=ends,
        minutes=minutes,
        required_certification=required_certification,
    )
    return member


def create_shift(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    staff_code: str,
    shift_kind: str,
    starts_at: str,
    ends_at: str,
    required_certification: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    site_code = v.require_code(site_code, "site_code")
    staff_code = v.require_code(staff_code, "staff_code")
    starts, ends, minutes = v.parse_time_window(starts_at, ends_at, noun="shift")
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "staff_code": staff_code,
        "shift_kind": v.require_choice(shift_kind, SHIFT_KINDS, "shift_kind"),
        "starts_at": v.format_datetime(starts),
        "ends_at": v.format_datetime(ends),
        "status": "scheduled",
        "required_certification": v.optional_choice(
            required_certification, CERTIFICATIONS, "required_certification"
        ),
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "shifts", code, "shift")
        _require_rosterable(
            store,
            site_code=site_code,
            staff_code=staff_code,
            starts=starts,
            ends=ends,
            minutes=minutes,
            required_certification=values["required_certification"],  # type: ignore[arg-type]
        )
        return insert_audited(
            store,
            "shifts",
            "shift",
            values,
            actor=actor,
            detail={
                "site": site_code,
                "staff": staff_code,
                "kind": values["shift_kind"],
                "minutes": minutes,
            },
            enrich=_enrich,
        )


get_shift = getter("shifts", "shift", _enrich)

list_shifts = lister(
    "shifts",
    SHIFT_STATUSES,
    ("code", "notes"),
    filters=(("site_code", None), ("staff_code", None), ("shift_kind", SHIFT_KINDS)),
    enrich=_enrich,
)

set_shift_status = status_setter(
    "shifts", "shift", SHIFT_STATUSES, SHIFT_TRANSITIONS, enrich=_enrich
)


def require_duty_operator(
    store: Store, *, staff_code: str, site_code: str, starts: datetime, ends: datetime
) -> Row:
    """A run's duty operator must hold a night shift covering the run.

    Refusal, not a warning: naming a duty operator asserts someone is on
    duty for the whole window at that site, and a roster that does not
    back the assertion is a scheduling error to fix, not to annotate.
    """
    member = staff_domain.require_active_staff(store, staff_code)
    covering = store.query_one(
        f"SELECT code FROM shifts WHERE staff_code = ? AND site_code = ? "  # noqa: S608
        f"AND shift_kind = 'night' AND status IN ({_LIVE_SQL}) "
        "AND starts_at <= ? AND ends_at >= ? ORDER BY starts_at LIMIT 1",
        (staff_code, site_code, v.format_datetime(starts), v.format_datetime(ends)),
    )
    if covering is None:
        raise ConflictError(
            f"duty operator {staff_code} holds no night shift at {site_code} covering "
            f"{v.format_datetime(starts)} to {v.format_datetime(ends)}",
            code="duty_operator_not_on_shift",
        )
    return member


def check_shift_candidate(
    store: Store,
    *,
    staff_code: str,
    site_code: str,
    shift_kind: str,
    starts_at: str,
    ends_at: str,
    required_certification: str | None = None,
) -> dict[str, object]:
    """Dry-run a proposed shift: would the roster accept it, and why not?

    Runs exactly the creation checks (active staff, live site, length,
    certification, overlap, rest) without writing, so a coordinator can
    test a roster change before committing it. A refusal is a partial
    answer carrying the typed code creation would have raised.
    """
    staff_code = v.require_code(staff_code, "staff_code")
    site_code = v.require_code(site_code, "site_code")
    shift_kind = v.require_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    starts, ends, minutes = v.parse_time_window(starts_at, ends_at, noun="shift")
    certification = v.optional_choice(
        required_certification, CERTIFICATIONS, "required_certification"
    )
    result: dict[str, object] = {
        "staff_code": staff_code,
        "site_code": site_code,
        "shift_kind": shift_kind,
        "starts_at": v.format_datetime(starts),
        "ends_at": v.format_datetime(ends),
        "duration_minutes": minutes,
        "ok": True,
        "conflict_code": None,
        "message": "shift can be rostered as proposed",
    }
    try:
        _require_rosterable(store, site_code, staff_code, starts, ends, minutes, certification)
    except (ConflictError, NotFoundError) as error:
        result.update(ok=False, conflict_code=error.code, message=error.message)
    return result
