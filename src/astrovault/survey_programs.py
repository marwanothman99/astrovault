"""Survey cadence programs and deterministic visit generation.

A program revisits one field on one telescope (optionally the mounted
instrument and one of its exposure configurations) every
``cadence_hours`` whole hours, ``visits_planned`` times, inside an
inclusive ``starts_on``..``ends_on`` date window. Generation is
deterministic: slots are ``starts_at + k * cadence`` and the first
generation stamps ``schedule_anchor_at``; later generations must start
on that anchor grid, so re-running generation is idempotent — slots
that already have a visit (any status) are reported skipped, never
duplicated (the unique index is the backstop).

Slots outside the program window or overlapping a live blocking
maintenance window (site/telescope/instrument scope, visit occupying
``visit_minutes`` from its slot) are not created and not silently
dropped: they are listed as conflicts and the CLI exits 1. The rest
of the schedule still commits.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import registry_common as rc
from astrovault import safety_common as sc
from astrovault import validation as v
from astrovault.declarations import (
    MAINTENANCE_LIVE_STATUSES,
    SURVEY_PROGRAM_STATUSES,
    SURVEY_PROGRAM_TRANSITIONS,
)
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope

MAX_CADENCE_HOURS = 8760
MAX_VISITS_PLANNED = 10_000
MAX_VISIT_MINUTES = 1440


def enrich_program(row: Row) -> Row:
    starts = v.parse_date(str(row["starts_on"]), "starts_on")
    ends = v.parse_date(str(row["ends_on"]), "ends_on")
    row["window_days"] = (ends - starts).days + 1
    row["cadence_minutes"] = int(row["cadence_hours"]) * 60
    return row


def _require_mounted(store: Store, telescope_code: str, instrument_code: str) -> Row:
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["telescope_code"] != telescope_code:
        raise conflict(
            "instrument_not_mounted",
            f"instrument {instrument_code} is not mounted on {telescope_code} "
            f"(mounted on: {instrument['telescope_code'] or 'nothing'})",
        )
    return instrument


def create_survey_program(
    store: Store,
    *,
    actor: str,
    code: str,
    field_code: str,
    telescope_code: str,
    cadence_hours: int,
    visits_planned: int,
    starts_on: str,
    ends_on: str,
    instrument_code: str | None = None,
    config_code: str | None = None,
    visit_minutes: int = 60,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    field_code = v.require_code(field_code, "field_code")
    telescope_code = v.require_code(telescope_code, "telescope_code")
    instrument_code = v.optional_code(instrument_code, "instrument_code")
    config_code = v.optional_code(config_code, "config_code")
    if config_code is not None and instrument_code is None:
        raise refuse(
            "config_without_instrument",
            "an exposure config reference requires the program instrument",
        )
    starts = v.parse_date(starts_on, "starts_on")
    ends = v.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise refuse(
            "invalid_date_range", f"ends_on {ends.isoformat()} is before {starts.isoformat()}"
        )
    values = rc.coded_values(
        code,
        "draft",
        field_code=field_code,
        telescope_code=telescope_code,
        instrument_code=instrument_code,
        config_code=config_code,
        cadence_hours=v.require_int(
            cadence_hours, "cadence_hours", minimum=1, maximum=MAX_CADENCE_HOURS
        ),
        visits_planned=v.require_int(
            visits_planned, "visits_planned", minimum=1, maximum=MAX_VISITS_PLANNED
        ),
        visit_minutes=v.require_int(
            visit_minutes, "visit_minutes", minimum=1, maximum=MAX_VISIT_MINUTES
        ),
        starts_on=starts.isoformat(),
        ends_on=ends.isoformat(),
        schedule_anchor_at=None,
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "survey_programs", code, "survey_program")
        field = store.fetch("survey_fields", field_code, "survey_field")
        if field["status"] == "completed":
            raise state(
                "survey_field_completed",
                f"survey field {field_code} is completed; it takes no new programs",
            )
        require_live_telescope(store, telescope_code)
        if instrument_code is not None:
            _require_mounted(store, telescope_code, instrument_code)
        if config_code is not None:
            config = store.fetch("instrument_configs", config_code, "config")
            if config["instrument_code"] != instrument_code:
                raise conflict(
                    "config_instrument_mismatch",
                    f"config {config_code} belongs to instrument "
                    f"{config['instrument_code']}, not {instrument_code}",
                )
            if config["status"] == "retired":
                raise state("config_retired", f"config {config_code} is retired")
        return insert_audited(
            store,
            "survey_programs",
            "survey_program",
            values,
            actor,
            field=field_code,
            telescope=telescope_code,
            cadence_hours=values["cadence_hours"],
            enrich=enrich_program,
        )


get_survey_program = getter("survey_programs", "survey_program", enrich_program)

list_survey_programs = lister(
    "survey_programs",
    SURVEY_PROGRAM_STATUSES,
    ("code", "notes"),
    filters=(
        ("field_code", None),
        ("telescope_code", None),
        ("instrument_code", None),
        ("config_code", None),
    ),
    parent=("field_code", "survey_fields", "survey_field"),
    enrich=enrich_program,
)


def _guard_program_activate(store: Store, program: Row, status: str) -> None:
    if status != "active":
        return
    field = store.fetch("survey_fields", str(program["field_code"]), "survey_field")
    if field["status"] != "active":
        raise state(
            "survey_field_not_active",
            f"survey field {field['code']} is {field['status']}; "
            "activate the field before its program",
        )


set_survey_program_status = status_setter(
    "survey_programs",
    "survey_program",
    SURVEY_PROGRAM_STATUSES,
    SURVEY_PROGRAM_TRANSITIONS,
    guard=_guard_program_activate,
    enrich=enrich_program,
)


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
    actor, code = v.require_actor_code(actor, code)
    start = v.require_minute_aligned(v.parse_datetime(starts_at, "starts_at"), "starts_at")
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
            else v.require_int(count, "count", minimum=1, maximum=MAX_VISITS_PLANNED)
        )
        anchor_text = program["schedule_anchor_at"]
        if anchor_text:
            anchor = v.parse_datetime(str(anchor_text), "schedule_anchor_at")
            offset = start - anchor
            if offset < timedelta(0) or offset % cadence != timedelta(0):
                raise refuse(
                    "schedule_anchor_mismatch",
                    f"starts_at {v.format_datetime(start)} is not on the cadence grid "
                    f"anchored at {anchor_text} every {program['cadence_hours']}h",
                )
        slots = [start + cadence * index for index in range(total)]
        slot_texts = [v.format_datetime(slot) for slot in slots]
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
            store, program, slot_texts[0], v.format_datetime(slots[-1] + visit_span)
        )
        window_starts = v.parse_date(str(program["starts_on"]), "starts_on").isoformat()
        window_end = (
            v.parse_date(str(program["ends_on"]), "ends_on") + timedelta(days=1)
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
            slot_end = v.format_datetime(slot + visit_span)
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
            rc.update_row(store, "survey_programs", code, {"schedule_anchor_at": slot_texts[0]})
        store.audit(
            actor,
            "survey_program.generate_visits",
            "survey_program",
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
