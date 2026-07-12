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

from astrovault import staff as staff_domain
from astrovault import validation_text as vt
from astrovault import vocab_coordination as vc
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import coded_values
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, parse_time_window


def _enrich(row: Row) -> Row:
    starts = parse_datetime(str(row["starts_at"]), "starts_at")
    ends = parse_datetime(str(row["ends_at"]), "ends_at")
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
    starts_text, ends_text = format_datetime(starts), format_datetime(ends)
    clash = store.query_one(
        "SELECT code, starts_at, ends_at FROM shifts WHERE staff_code = ? "
        "AND status IN (?, ?, ?) AND starts_at < ? AND ends_at > ? "
        "AND (? IS NULL OR code != ?) ORDER BY starts_at LIMIT 1",
        (
            staff_code,
            *vc.SHIFT_LIVE_STATUSES,
            ends_text,
            starts_text,
            exclude_shift_code,
            exclude_shift_code,
        ),
    )
    if clash is not None:
        raise conflict(
            "shift_overlap",
            f"staff member {staff_code} already has shift {clash['code']} "
            f"({clash['starts_at']} to {clash['ends_at']}) overlapping this window",
        )
    min_rest = int(member["min_rest_minutes"])
    if min_rest == 0:
        return
    neighbours = (
        store.query_one(
            "SELECT code, ends_at AS edge FROM shifts WHERE staff_code = ? "
            "AND status IN (?, ?, ?) AND ends_at <= ? "
            "AND (? IS NULL OR code != ?) ORDER BY ends_at DESC LIMIT 1",
            (
                staff_code,
                *vc.SHIFT_LIVE_STATUSES,
                starts_text,
                exclude_shift_code,
                exclude_shift_code,
            ),
        ),
        store.query_one(
            "SELECT code, starts_at AS edge FROM shifts WHERE staff_code = ? "
            "AND status IN (?, ?, ?) AND starts_at >= ? "
            "AND (? IS NULL OR code != ?) ORDER BY starts_at LIMIT 1",
            (
                staff_code,
                *vc.SHIFT_LIVE_STATUSES,
                ends_text,
                exclude_shift_code,
                exclude_shift_code,
            ),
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
            raise conflict(
                "shift_rest_violation",
                f"shift would leave {staff_code} only {gap_minutes} minutes of rest "
                f"beside shift {neighbour['code']}; minimum is {min_rest} minutes",
            )


def _edge(row: Row | None, fallback: datetime) -> datetime:
    return parse_datetime(str(row["edge"]), "edge") if row else fallback


def check_shift_eligibility(
    store: Store,
    member: Row,
    starts: datetime,
    ends: datetime,
    minutes: int,
    required_certification: str | None,
    exclude_shift_code: str | None = None,
) -> None:
    """Length, certification, overlap, and rest for one assignment."""
    if minutes > int(member["max_shift_minutes"]):
        raise conflict(
            "shift_exceeds_max_minutes",
            f"shift of {minutes} minutes exceeds {member['code']}'s maximum "
            f"shift length of {member['max_shift_minutes']} minutes",
        )
    if required_certification is not None:
        staff_domain.require_certification(
            store, str(member["code"]), required_certification, (starts.date(), ends.date())
        )
    check_staff_availability(store, member, starts, ends, exclude_shift_code=exclude_shift_code)


def require_live_site(store: Store, site_code: str) -> Row:
    """Fetch a site that may still roster shifts (not decommissioned)."""
    site = store.fetch("sites", site_code, "site")
    if site["status"] == "decommissioned":
        raise conflict(
            "site_decommissioned",
            f"site {site_code} is decommissioned; no shifts are rostered there",
        )
    return site


def require_rosterable(
    store: Store,
    site_code: str,
    staff_code: str,
    starts: datetime,
    ends: datetime,
    minutes: int,
    required_certification: str | None,
) -> Row:
    """Live site, active member, and full eligibility for one assignment."""
    require_live_site(store, site_code)
    member = staff_domain.require_active_staff(store, staff_code)
    check_shift_eligibility(store, member, starts, ends, minutes, required_certification)
    return member


_insert = inserter("shifts", "shift", enrich=_enrich)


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
    actor, code = vt.require_actor_code(actor, code)
    site_code, staff_code = vt.require_codes(site_code=site_code, staff_code=staff_code)
    starts, ends, minutes = parse_time_window(starts_at, ends_at, noun="shift")
    values = coded_values(
        code,
        status="scheduled",
        site_code=site_code,
        staff_code=staff_code,
        shift_kind=vt.require_choice(shift_kind, vc.SHIFT_KINDS, "shift_kind"),
        starts_at=format_datetime(starts),
        ends_at=format_datetime(ends),
        required_certification=vt.optional_choice(
            required_certification, vc.CERTIFICATIONS, "required_certification"
        ),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        require_rosterable(
            store,
            site_code=site_code,
            staff_code=staff_code,
            starts=starts,
            ends=ends,
            minutes=minutes,
            required_certification=values["required_certification"],  # type: ignore[arg-type]
        )
        return _insert(
            store,
            values,
            actor,
            site=site_code,
            staff=staff_code,
            kind=values["shift_kind"],
            minutes=minutes,
        )


get_shift, list_shifts, set_shift_status = entity_shapes(
    "shifts",
    "shift",
    vc.SHIFT_STATUSES,
    vc.SHIFT_TRANSITIONS,
    ("code", "notes"),
    filters=(("site_code", None), ("staff_code", None), ("shift_kind", vc.SHIFT_KINDS)),
    enrich=_enrich,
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
        "SELECT code FROM shifts WHERE staff_code = ? AND site_code = ? "
        "AND shift_kind = 'night' AND status IN (?, ?, ?) "
        "AND starts_at <= ? AND ends_at >= ? ORDER BY starts_at LIMIT 1",
        (
            staff_code,
            site_code,
            *vc.SHIFT_LIVE_STATUSES,
            format_datetime(starts),
            format_datetime(ends),
        ),
    )
    if covering is None:
        raise conflict(
            "duty_operator_not_on_shift",
            f"duty operator {staff_code} holds no night shift at {site_code} covering "
            f"{format_datetime(starts)} to {format_datetime(ends)}",
        )
    return member
