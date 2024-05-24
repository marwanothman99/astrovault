"""Queue scheduling assistant: propose an ordered plan for one night.

Candidates come from explicit ``CODE:MINUTES[:PRIORITY]`` specs or, when
none are given, from planned-but-unobserved run targets on awarded
allocations for the telescope (grouped per target, strictest profile
wins). Placement is a deterministic time-stepping greedy: at the
cursor, every candidate whose whole block satisfies its constraint
profile at start/midpoint/end is scored (priority, altitude, Moon) and
the best score wins, ties broken by target code; if none fits, the
cursor advances five minutes. Suggesting writes nothing and ignores
existing bookings; applying creates the run and its target plan in one
transaction through the usual domain rules, so conflicts are rechecked
and refuse the whole apply.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import cast

from astrovault import astro, astro_bodies, visibility
from astrovault import constraints as constraint_profiles
from astrovault import validation as v
from astrovault.allocations import fetch_allocation
from astrovault.errors import ConflictError
from astrovault.queue_candidates import Candidate, derived_candidates, explicit_candidates
from astrovault.run_targets import add_run_target
from astrovault.runs import create_run
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope

PRIORITY_POINTS = {"critical": 100.0, "high": 60.0, "normal": 30.0, "low": 10.0}
_STEP = timedelta(minutes=5)


def _block_evaluations(site: Row, candidate: Candidate, start: datetime) -> list[dict[str, object]]:
    end = start + timedelta(minutes=candidate.planned_minutes)
    return [
        visibility.evaluate_instant(
            latitude_deg=float(site["latitude_deg"]),
            longitude_deg=float(site["longitude_deg"]),
            ra_deg=candidate.ra_deg,
            dec_deg=candidate.dec_deg,
            moment=moment,
            constraints=candidate.profile,
        )
        for moment in constraint_profiles.window_instants(start, end)
    ]


def _feasible(site: Row, candidate: Candidate, start: datetime) -> bool:
    return all(evaluation["ok"] for evaluation in _block_evaluations(site, candidate, start))


def _score(candidate: Candidate, midpoint: dict[str, object]) -> dict[str, float]:
    altitude = float(midpoint["altitude_deg"])  # type: ignore[arg-type]
    illumination = float(midpoint["moon_illumination_percent"]) / 100.0  # type: ignore[arg-type]
    separation = float(midpoint["moon_separation_deg"])  # type: ignore[arg-type]
    parts = {
        "priority": PRIORITY_POINTS[candidate.priority],
        "altitude": astro.rounded(max(altitude, 0.0) / 90.0 * 20.0, 3),
        "moon": astro.rounded((1.0 - illumination) * (min(separation, 90.0) / 90.0) * 10.0, 3),
    }
    parts["total"] = astro.rounded(sum(parts.values()), 3)
    return parts


def _align_up(moment: datetime) -> datetime:
    epoch = datetime(2000, 1, 1, tzinfo=moment.tzinfo)
    steps = -(-int((moment - epoch).total_seconds()) // 300)
    return epoch + timedelta(seconds=steps * 300)


def _unscheduled_reason(
    site: Row, candidate: Candidate, bounds: tuple[datetime, datetime] | None, on_date: date
) -> dict[str, object]:
    base: dict[str, object] = {
        "target_code": candidate.target_code,
        "planned_minutes": candidate.planned_minutes,
        "priority": candidate.priority,
    }
    if bounds is None:
        return {**base, "reason": "no_dark_time", "detail": "no civil darkness this night"}
    start, end = bounds
    cursor = start
    codes: set[str] = set()
    while cursor + timedelta(minutes=candidate.planned_minutes) <= end:
        evaluations = _block_evaluations(site, candidate, cursor)
        if all(evaluation["ok"] for evaluation in evaluations):
            return {
                **base,
                "reason": "insufficient_dark_time",
                "detail": "feasible earlier in the night but displaced by scheduled blocks",
            }
        for evaluation in evaluations:
            found = evaluation["violations"]
            assert isinstance(found, list)  # noqa: S101 - built by evaluate_instant
            codes.update(str(item["code"]) for item in found)
        cursor += _STEP
    max_altitude = astro.transit_altitude_degrees(float(site["latitude_deg"]), candidate.dec_deg)
    if max_altitude < candidate.profile.min_altitude_deg:
        reason, detail = "never_visible", f"max altitude {astro.rounded(max_altitude)} deg"
    elif (
        "moon_illumination_above_maximum" in codes
        and codes
        <= {
            "moon_illumination_above_maximum",
            "twilight_not_dark",
            "altitude_below_minimum",
            "airmass_above_maximum",
        }
        and _moon_blocked(site, candidate, on_date)
    ):
        reason, detail = "moon_illumination", "Moon illumination exceeds the profile all night"
    elif candidate.planned_minutes > _dark_minutes(site, candidate, on_date):
        reason, detail = "insufficient_dark_time", "block longer than the required darkness"
    else:
        reason, detail = "constraint_violation", ", ".join(sorted(codes))
    return {**base, "reason": reason, "detail": detail}


def _moon_blocked(site: Row, candidate: Candidate, on_date: date) -> bool:
    start, _end = astro_bodies.night_window(on_date, float(site["longitude_deg"]))
    midnight = start + timedelta(hours=12)
    illumination = astro_bodies.moon_illumination(midnight) * 100.0
    return illumination > candidate.profile.max_moon_illumination_percent


def _dark_minutes(site: Row, candidate: Candidate, on_date: date) -> int:
    summary = astro_bodies.twilight_summary(
        float(site["latitude_deg"]),
        float(site["longitude_deg"]),
        on_date,
        candidate.profile.depression_deg,
    )
    minutes = summary["dark_minutes"]
    assert isinstance(minutes, int)  # noqa: S101 - built by twilight_summary
    return minutes


def suggest_schedule(
    store: Store,
    *,
    telescope_code: str,
    on_date: str,
    allocation_id: int | None = None,
    candidates: list[str] | None = None,
) -> dict[str, object]:
    """Propose an ordered block plan; writes nothing."""
    telescope_code = v.require_code(telescope_code, "telescope_code")
    allocation_id = v.optional_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    day = v.parse_date(on_date, "date")
    require_live_telescope(store, telescope_code)
    if allocation_id is not None:
        allocation = fetch_allocation(store, allocation_id)
        if allocation["telescope_code"] != telescope_code:
            raise ConflictError(
                f"allocation {allocation_id} is for telescope "
                f"{allocation['telescope_code']}, not {telescope_code}",
                code="allocation_telescope_mismatch",
            )
    site = constraint_profiles.site_for_telescope(store, telescope_code)
    pool = (
        explicit_candidates(store, candidates, allocation_id)
        if candidates
        else derived_candidates(store, telescope_code, allocation_id)
    )
    window_start, window_end = astro_bodies.night_window(day, float(site["longitude_deg"]))
    civil = astro_bodies.dark_intervals(
        float(site["latitude_deg"]),
        float(site["longitude_deg"]),
        window_start,
        window_end,
        6.0,
    )
    bounds: tuple[datetime, datetime] | None = None
    blocks: list[dict[str, object]] = []
    remaining = list(pool)
    if civil:
        bounds = (_align_up(civil[0][0]), civil[-1][1])
        cursor, night_end = bounds
        while remaining and cursor < night_end:
            scored: list[tuple[float, str, Candidate, dict[str, object]]] = []
            for candidate in remaining:
                if cursor + timedelta(minutes=candidate.planned_minutes) > night_end:
                    continue
                evaluations = _block_evaluations(site, candidate, cursor)
                if all(evaluation["ok"] for evaluation in evaluations):
                    score = _score(candidate, evaluations[1])
                    scored.append(
                        (-score["total"], candidate.target_code, candidate, evaluations[1])
                    )
            if not scored:
                cursor += _STEP
                continue
            scored.sort(key=lambda item: (item[0], item[1]))
            _neg, _code, chosen, midpoint = scored[0]
            end = cursor + timedelta(minutes=chosen.planned_minutes)
            blocks.append(
                {
                    "sequence": len(blocks) + 1,
                    "target_code": chosen.target_code,
                    "proposal_code": chosen.proposal_code,
                    "starts_at": astro_bodies.format_instant(cursor),
                    "ends_at": astro_bodies.format_instant(end),
                    "planned_minutes": chosen.planned_minutes,
                    "priority": chosen.priority,
                    "altitude_at_midpoint_deg": midpoint["altitude_deg"],
                    "airmass_at_midpoint": midpoint["airmass"],
                    "score": _score(chosen, midpoint),
                }
            )
            remaining.remove(chosen)
            cursor = end
    unscheduled = [_unscheduled_reason(site, candidate, bounds, day) for candidate in remaining]
    return {
        "telescope_code": telescope_code,
        "site_code": site["code"],
        "date": day.isoformat(),
        "allocation_id": allocation_id,
        "window_starts_at": astro_bodies.format_instant(window_start),
        "window_ends_at": astro_bodies.format_instant(window_end),
        "candidate_count": len(pool),
        "blocks": blocks,
        "unscheduled": unscheduled,
        "scheduled_minutes": sum(cast(int, block["planned_minutes"]) for block in blocks),
        "applied": False,
    }


def apply_schedule(
    store: Store,
    *,
    actor: str,
    run_code: str,
    telescope_code: str,
    on_date: str,
    allocation_id: int,
    observer_code: str,
    instrument_code: str | None = None,
    candidates: list[str] | None = None,
) -> dict[str, object]:
    """Suggest, then book the plan as one run in a single transaction."""
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    with store.transaction():
        plan = suggest_schedule(
            store,
            telescope_code=telescope_code,
            on_date=on_date,
            allocation_id=allocation_id,
            candidates=candidates,
        )
        blocks = plan["blocks"]
        assert isinstance(blocks, list)  # noqa: S101 - built above
        if not blocks:
            raise ConflictError(
                "no candidate block fits this night; nothing to apply",
                code="no_schedulable_blocks",
            )
        run = create_run(
            store,
            actor=actor,
            code=run_code,
            allocation_id=allocation_id,
            telescope_code=telescope_code,
            instrument_code=instrument_code,
            observer_code=observer_code,
            starts_at=str(blocks[0]["starts_at"]),
            ends_at=str(blocks[-1]["ends_at"]),
            notes=f"queue schedule for {plan['date']}",
        )
        for block in blocks:
            add_run_target(
                store,
                actor=actor,
                run_code=run_code,
                target_code=str(block["target_code"]),
                sequence=cast(int, block["sequence"]),
                planned_minutes=cast(int, block["planned_minutes"]),
                priority=str(block["priority"]),
            )
        store.audit(
            actor,
            "schedule.apply",
            "run",
            run_code,
            {"date": plan["date"], "blocks": len(blocks), "telescope": telescope_code},
        )
        plan["applied"] = True
        plan["run"] = run
        return plan
