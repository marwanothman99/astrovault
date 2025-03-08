"""Greedy roster planning: fill staffing requirements, fairly.

For each date the planner compares the configured minimum against the
distinct staff already rostered and proposes assignments for the
shortfall. Candidates pass the exact eligibility checks shift creation
applies, plus overlap/rest against earlier proposals, and are ordered
by rostered minutes (least loaded first), home site, then code.
Applying a plan rechecks every assignment through ``create_shift``;
refusals are reported, never forced, and do not roll back successes.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from astrovault import shifts as shifts_domain
from astrovault.declarations_coordination import (
    CERTIFICATIONS,
    SHIFT_KINDS,
    STAFF_ROLES,
)
from astrovault.errors import ConflictError, refuse
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_range,
)
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    optional_choice,
    require_actor,
    require_choice,
    require_code,
)

# Default UTC window per kind, as (start hour, duration minutes). A
# night shift starts in the evening and crosses midnight; on-call is a
# twelve-hour daytime cover block. Callers may override both.
KIND_WINDOWS: dict[str, tuple[int, int]] = {
    "night": (20, 480),
    "day": (8, 480),
    "maintenance": (9, 480),
    "on-call": (0, 720),
    "visitor-program": (18, 240),
}
MAX_PLAN_DAYS = 62


def plan_roster(
    store: Store,
    *,
    site_code: str,
    from_date: str,
    to_date: str,
    shift_kind: str,
    required_certification: str | None = None,
    staff_role: str | None = None,
    start_hour: int | None = None,
    duration_minutes: int | None = None,
) -> dict[str, object]:
    """Propose assignments filling one kind's shortfall over a range."""
    site_code = require_code(site_code, "site_code")
    shifts_domain.require_live_site(store, site_code)
    span = parse_range(from_date, to_date)
    if span.from_date is None or span.to_date is None:
        raise refuse("invalid_date_range", "plan range needs both dates")
    days = (span.to_date - span.from_date).days + 1
    if days > MAX_PLAN_DAYS:
        raise refuse(
            "plan_range_too_long",
            f"plan spans {days} days; at most {MAX_PLAN_DAYS} are planned at once",
        )
    shift_kind = require_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    certification = optional_choice(
        required_certification, CERTIFICATIONS, "required_certification"
    )
    role = optional_choice(staff_role, STAFF_ROLES, "staff_role")
    default_hour, default_minutes = KIND_WINDOWS[shift_kind]
    hour = (
        default_hour
        if start_hour is None
        else require_int(start_hour, "start_hour", minimum=0, maximum=23)
    )
    minutes = (
        default_minutes
        if duration_minutes is None
        else require_int(duration_minutes, "duration_minutes", minimum=30, maximum=1440)
    )
    minimum = _requirement(store, site_code, shift_kind)
    members = _candidates(store, role)
    load = _rostered_minutes(store, span.from_date, span.to_date)
    proposed: dict[str, list[tuple[datetime, datetime]]] = {}
    proposals: list[Row] = []
    unfilled: list[Row] = []
    for offset in range(days):
        day = span.from_date + timedelta(days=offset)
        starts = datetime.combine(day, time(hour), tzinfo=timezone.utc)
        ends = starts + timedelta(minutes=minutes)
        already = _rostered_staff(store, site_code, shift_kind, day)
        needed = max(minimum - len(already), 0)
        chosen = _choose(
            store,
            members,
            already=already,
            needed=needed,
            starts=starts,
            ends=ends,
            minutes=minutes,
            certification=certification,
            proposed=proposed,
            load=load,
            site_code=site_code,
        )
        for member in chosen:
            code = str(member["code"])
            proposed.setdefault(code, []).append((starts, ends))
            load[code] = load.get(code, 0) + minutes
            proposals.append(
                {
                    "date": day.isoformat(),
                    "staff_code": code,
                    "full_name": member["full_name"],
                    "site_code": site_code,
                    "shift_kind": shift_kind,
                    "starts_at": format_datetime(starts),
                    "ends_at": format_datetime(ends),
                    "duration_minutes": minutes,
                }
            )
        if len(chosen) < needed:
            unfilled.append(
                {
                    "date": day.isoformat(),
                    "min_staff": minimum,
                    "already_rostered": len(already),
                    "proposed": len(chosen),
                    "deficit": needed - len(chosen),
                }
            )
    return {
        "site_code": site_code,
        "shift_kind": shift_kind,
        "from_date": span.from_date.isoformat(),
        "to_date": span.to_date.isoformat(),
        "min_staff": minimum,
        "required_certification": certification,
        "proposals": proposals,
        "proposal_count": len(proposals),
        "unfilled": unfilled,
        "fully_staffed": not unfilled,
    }


def _requirement(store: Store, site_code: str, shift_kind: str) -> int:
    row = store.query_one(
        "SELECT min_staff FROM site_staffing_requirements "
        "WHERE site_code = ? AND shift_kind = ?",
        (site_code, shift_kind),
    )
    return int(row["min_staff"]) if row else 0


def _candidates(store: Store, role: str | None) -> list[Row]:
    return store.query(
        "SELECT * FROM staff_members WHERE status = 'active' "
        "AND (:role IS NULL OR staff_role = :role) ORDER BY code LIMIT 500",
        {"role": role},
    )


def _rostered_minutes(store: Store, first: date, last: date) -> dict[str, int]:
    rows = store.query(
        "SELECT staff_code, CAST(SUM((julianday(ends_at) - julianday(starts_at)) "
        "* 1440 + 0.5) AS INTEGER) AS minutes FROM shifts "
        "WHERE status IN ('scheduled', 'active', 'completed') "
        "AND starts_at >= ? AND starts_at < ? GROUP BY staff_code",
        (f"{first.isoformat()}T00:00:00Z", f"{(last + timedelta(days=1)).isoformat()}T00:00:00Z"),
    )
    return {str(row["staff_code"]): int(row["minutes"]) for row in rows}


def _rostered_staff(store: Store, site_code: str, shift_kind: str, day: date) -> set[str]:
    rows = store.query(
        "SELECT DISTINCT staff_code FROM shifts WHERE site_code = ? "
        "AND shift_kind = ? AND status IN ('scheduled', 'active', 'completed') "
        "AND starts_at < ? AND ends_at > ?",
        (
            site_code,
            shift_kind,
            f"{(day + timedelta(days=1)).isoformat()}T00:00:00Z",
            f"{day.isoformat()}T00:00:00Z",
        ),
    )
    return {str(row["staff_code"]) for row in rows}


def _choose(
    store: Store,
    members: list[Row],
    *,
    already: set[str],
    needed: int,
    starts: datetime,
    ends: datetime,
    minutes: int,
    certification: str | None,
    proposed: dict[str, list[tuple[datetime, datetime]]],
    load: dict[str, int],
    site_code: str,
) -> list[Row]:
    if needed == 0:
        return []
    ranked = sorted(
        members,
        key=lambda member: (
            load.get(str(member["code"]), 0),
            member["home_site_code"] != site_code,
            str(member["code"]),
        ),
    )
    chosen: list[Row] = []
    for member in ranked:
        if len(chosen) == needed:
            break
        code = str(member["code"])
        if code in already:
            continue
        if not _fits_proposals(member, proposed.get(code, []), starts, ends):
            continue
        try:
            shifts_domain.check_shift_eligibility(
                store, member, starts, ends, minutes, certification
            )
        except ConflictError:
            continue
        chosen.append(member)
    return chosen


def _fits_proposals(
    member: Row, windows: list[tuple[datetime, datetime]], starts: datetime, ends: datetime
) -> bool:
    """Overlap and rest against assignments this plan already proposed."""
    min_rest = int(member["min_rest_minutes"])
    for other_start, other_end in windows:
        if starts < other_end and other_start < ends:
            return False
        gap = (
            (starts - other_end) if starts >= other_end else (other_start - ends)
        ).total_seconds() // 60
        if gap < min_rest:
            return False
    return True


def apply_roster_plan(
    store: Store,
    *,
    actor: str,
    site_code: str,
    shift_kind: str,
    required_certification: str | None = None,
    **plan_kwargs: object,
) -> dict[str, object]:
    """Plan, then roster every proposal through the checked creator."""
    actor = require_actor(actor)
    plan = plan_roster(
        store,
        site_code=site_code,
        shift_kind=shift_kind,
        required_certification=required_certification,
        **plan_kwargs,  # type: ignore[arg-type]
    )
    created: list[Row] = []
    refused: list[Row] = []
    for proposal in plan["proposals"]:  # type: ignore[attr-defined]
        code = f"plan-{proposal['date']}-{proposal['staff_code']}"
        try:
            shift = shifts_domain.create_shift(
                store,
                actor=actor,
                code=code,
                site_code=site_code,
                staff_code=str(proposal["staff_code"]),
                shift_kind=shift_kind,
                starts_at=str(proposal["starts_at"]),
                ends_at=str(proposal["ends_at"]),
                required_certification=required_certification,
                notes="created by roster planner",
            )
        except ConflictError as error:
            refused.append(
                {
                    "date": proposal["date"],
                    "staff_code": proposal["staff_code"],
                    "code": error.code,
                    "message": error.message,
                }
            )
        else:
            created.append(
                {
                    "code": shift["code"],
                    "date": proposal["date"],
                    "staff_code": proposal["staff_code"],
                }
            )
    return {
        **{key: plan[key] for key in ("site_code", "shift_kind", "from_date", "to_date")},
        "created": created,
        "created_count": len(created),
        "refused": refused,
        "unfilled": plan["unfilled"],
        "fully_staffed": plan["fully_staffed"] and not refused,
    }
