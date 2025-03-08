"""Deterministic survey visit generation (see survey_programs).

Slots are ``starts_at + k * cadence_hours``; the first generation
stamps the program schedule anchor and later generations must start on
that grid, so re-running is idempotent (existing slots reported
skipped, never duplicated). Slots outside the program window or
overlapping a live blocking maintenance window (visit occupying
``visit_minutes``) are not created and not silently dropped: they are
listed as conflicts and the CLI exits 1, while the rest commits.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import registry_common as rc
from astrovault import safety_common as sc
from astrovault.declarations_operations import MAINTENANCE_LIVE_STATUSES
from astrovault.errors import refuse, state
from astrovault.store import Row, Store
from astrovault.survey_programs import MAX_VISITS_PLANNED
from astrovault.validation_dates import (
    format_datetime,
    parse_date,
    parse_datetime,
    require_minute_aligned,
)
from astrovault.validation_numbers import require_int
from astrovault.validation_text import require_actor_code


def _blocking_windows(store: Store, program: Row, first: str, last: str) -> list[Row]:
    """Live blocking maintenance windows covering the program's assets."""
    telescope = store.fetch("telescopes", str(program["telescope_code"]), "telescope")
    assets = sc.RunAssets(
        str(telescope["site_code"]),
        str(program["telescope_code"]),
        program["instrument_code"],
    )
    params = assets.scope_params()
    params.update({"first": first, "last": last})
    live = ", ".join(f":live_{index}" for index in range(len(MAINTENANCE_LIVE_STATUSES)))
    params.update(
        {f"live_{index}": status for index, status in enumerate(MAINTENANCE_LIVE_STATUSES)}
    )
    return store.query(
        "SELECT code, scope_type, scope_code, starts_at, ends_at "  # noqa: S608
        f"FROM maintenance_windows WHERE blocks_scheduling = 1 AND status IN ({live}) "
        f"AND {sc.scope_match_sql()} AND starts_at < :last AND ends_at > :first "
        "ORDER BY starts_at, code",
        params,
    )


def generate_visits(
    store: Store,
    *,
    actor: str,
    code: str,
    starts_at: str,
    count: int | None = None,
) -> dict[str, object]:
    """Create cadence slots from ``starts_at``; see module docstring."""
    actor, code = require_actor_code(actor, code)
    start = require_minute_aligned(parse_datetime(starts_at, "starts_at"), "starts_at")
    with store.transaction():
        program = store.fetch("survey_programs", code, "survey_program")
        if program["status"] not in ("draft", "active"):
            raise state(
                "survey_program_not_generating",
                f"survey program {code} is {program['status']}; "
                "visits generate only for draft or active programs",
            )
        cadence = timedelta(hours=int(program["cadence_hours"]))
        total = (
            int(program["visits_planned"])
            if count is None
            else require_int(count, "count", minimum=1, maximum=MAX_VISITS_PLANNED)
        )
        anchor_text = program["schedule_anchor_at"]
        if anchor_text:
            anchor = parse_datetime(str(anchor_text), "schedule_anchor_at")
            offset = start - anchor
            if offset < timedelta(0) or offset % cadence != timedelta(0):
                raise refuse(
                    "schedule_anchor_mismatch",
                    f"starts_at {format_datetime(start)} is not on the cadence grid "
                    f"anchored at {anchor_text} every {program['cadence_hours']}h",
                )
        slots = [start + cadence * index for index in range(total)]
        slot_texts = [format_datetime(slot) for slot in slots]
        existing = {
            str(row["scheduled_at"])
            for row in store.query(
                "SELECT scheduled_at FROM survey_visits WHERE program_code = ? "
                "AND scheduled_at >= ? AND scheduled_at <= ?",
                (code, slot_texts[0], slot_texts[-1]),
            )
        }
        visit_span = timedelta(minutes=int(program["visit_minutes"]))
        windows = _blocking_windows(
            store, program, slot_texts[0], format_datetime(slots[-1] + visit_span)
        )
        window_starts = parse_date(str(program["starts_on"]), "starts_on").isoformat()
        window_end = (
            parse_date(str(program["ends_on"]), "ends_on") + timedelta(days=1)
        ).isoformat()
        created: list[dict[str, object]] = []
        skipped: list[str] = []
        conflicts: list[dict[str, object]] = []
        for slot, slot_text in zip(slots, slot_texts, strict=True):
            if slot_text in existing:
                skipped.append(slot_text)
                continue
            if not f"{window_starts}T00:00:00Z" <= slot_text < f"{window_end}T00:00:00Z":
                conflicts.append({"scheduled_at": slot_text, "reason": "outside_program_window"})
                continue
            slot_end = format_datetime(slot + visit_span)
            blocking = next(
                (
                    window
                    for window in windows
                    if str(window["starts_at"]) < slot_end and str(window["ends_at"]) > slot_text
                ),
                None,
            )
            if blocking is not None:
                conflicts.append(
                    {
                        "scheduled_at": slot_text,
                        "reason": "maintenance_window",
                        "maintenance_window_code": blocking["code"],
                        "scope": f"{blocking['scope_type']} {blocking['scope_code']}",
                    }
                )
                continue
            visit_id = rc.insert_row(
                store,
                "survey_visits",
                {"program_code": code, "scheduled_at": slot_text, "status": "scheduled"},
            )
            created.append({"id": visit_id, "scheduled_at": slot_text})
        if not anchor_text:
            rc.update_row(store, "survey_programs", code, schedule_anchor_at=slot_texts[0])
        store.audit_action(
            actor,
            "survey_program.generate_visits",
            code,
            starts_at=slot_texts[0],
            requested=total,
            created=len(created),
            skipped_existing=len(skipped),
            conflicts=len(conflicts),
        )
        return {
            "program_code": code,
            "schedule_anchor_at": anchor_text or slot_texts[0],
            "cadence_hours": int(program["cadence_hours"]),
            "requested": total,
            "created": created,
            "created_count": len(created),
            "skipped_existing": skipped,
            "skipped_count": len(skipped),
            "conflicts": conflicts,
            "conflict_count": len(conflicts),
        }
