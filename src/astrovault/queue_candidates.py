"""Queue-schedule candidates: explicit specs or derived from plans.

Explicit candidates are ``CODE:MINUTES[:PRIORITY]`` specs sharing the
allocation proposal's constraint profile (network defaults without an
allocation). Derived candidates are planned-but-unobserved run targets
on awarded allocations for the telescope, grouped per target with the
strictest profile among contributing proposals.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault import constraints as constraint_profiles
from astrovault import registry_common as rc
from astrovault.allocations import fetch_allocation
from astrovault.declarations_registry import RUN_TARGET_PRIORITIES
from astrovault.errors import conflict, refuse
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    require_choice,
    require_code,
)
from astrovault.visibility import ObservingConstraints


@dataclass(frozen=True)
class Candidate:
    target_code: str
    ra_deg: float
    dec_deg: float
    planned_minutes: int
    priority: str
    profile: ObservingConstraints
    proposal_code: str | None


def parse_candidate_spec(spec: str) -> tuple[str, int, str]:
    """``CODE:MINUTES[:PRIORITY]``; anything else is refused, not guessed."""
    parts = spec.split(":")
    if len(parts) not in (2, 3):
        raise refuse("invalid_candidate", f"candidate must be CODE:MINUTES[:PRIORITY]: {spec!r}")
    code = require_code(parts[0], "candidate target_code")
    try:
        minutes = int(parts[1], 10)
    except ValueError:
        raise refuse(
            "invalid_candidate", f"candidate minutes must be an integer: {spec!r}"
        ) from None
    minutes = require_int(minutes, "candidate planned_minutes", minimum=1, maximum=1440)
    priority = require_choice(
        parts[2] if len(parts) == 3 else "normal", RUN_TARGET_PRIORITIES, "candidate priority"
    )
    return code, minutes, priority


def _allocation_profile(
    store: Store, allocation_id: int | None
) -> tuple[ObservingConstraints, str | None]:
    if allocation_id is None:
        return ObservingConstraints(), None
    allocation = fetch_allocation(store, allocation_id)
    proposal = store.fetch("proposals", str(allocation["proposal_code"]), "proposal")
    return constraint_profiles.profile_from_row(proposal), str(proposal["code"])


def explicit_candidates(
    store: Store, specs: list[str], allocation_id: int | None
) -> list[Candidate]:
    profile, proposal_code = _allocation_profile(store, allocation_id)
    candidates: list[Candidate] = []
    seen: set[str] = set()
    for spec in specs:
        code, minutes, priority = parse_candidate_spec(spec)
        if code in seen:
            raise refuse("duplicate_candidate", f"candidate {code} given twice")
        seen.add(code)
        target = store.fetch("targets", code, "target")
        if target["status"] != "active":
            raise conflict("target_retired", f"target {code} is {target['status']}")
        candidates.append(
            Candidate(
                code,
                float(target["ra_deg"]),
                float(target["dec_deg"]),
                minutes,
                priority,
                profile,
                proposal_code,
            )
        )
    return candidates


def _strictest(rows: list[Row]) -> ObservingConstraints:
    profiles = [constraint_profiles.profile_from_row(row) for row in rows]
    twilight = max(profiles, key=lambda profile: profile.depression_deg).twilight_level
    return ObservingConstraints(
        min_altitude_deg=max(p.min_altitude_deg for p in profiles),
        max_airmass=min(p.max_airmass for p in profiles),
        max_moon_illumination_percent=min(p.max_moon_illumination_percent for p in profiles),
        min_moon_separation_deg=max(p.min_moon_separation_deg for p in profiles),
        twilight_level=twilight,
    )


def derived_candidates(
    store: Store, telescope_code: str, allocation_id: int | None
) -> list[Candidate]:
    fragment, params = rc.equals_clauses({"a.id": allocation_id})
    rows = store.query(
        "SELECT rt.target_code, t.ra_deg, t.dec_deg, p.*, "
        "SUM(rt.planned_minutes) AS planned_minutes, "
        "MAX(CASE rt.priority WHEN 'critical' THEN 3 WHEN 'high' THEN 2 "
        "WHEN 'normal' THEN 1 ELSE 0 END) AS priority_rank "
        "FROM run_targets rt "
        "JOIN observing_runs r ON r.code = rt.run_code "
        "JOIN allocations a ON a.id = r.allocation_id "
        "JOIN proposals p ON p.code = a.proposal_code "
        "JOIN targets t ON t.code = rt.target_code "
        "WHERE r.telescope_code = :telescope_code AND r.status = 'scheduled' "
        "AND rt.status = 'planned' AND a.status = 'awarded' AND t.status = 'active' AND "
        + fragment
        + " GROUP BY rt.target_code, p.code ORDER BY rt.target_code, p.code",
        {**params, "telescope_code": telescope_code},
    )
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["target_code"]), []).append(row)
    candidates: list[Candidate] = []
    for code in sorted(grouped):
        group = grouped[code]
        rank = max(int(row["priority_rank"]) for row in group)
        priority = ("low", "normal", "high", "critical")[rank]
        candidates.append(
            Candidate(
                target_code=code,
                ra_deg=float(group[0]["ra_deg"]),
                dec_deg=float(group[0]["dec_deg"]),
                planned_minutes=min(sum(int(row["planned_minutes"]) for row in group), 1440),
                priority=priority,
                profile=_strictest(group),
                proposal_code=str(group[0]["code"]) if len(group) == 1 else None,
            )
        )
    return candidates
