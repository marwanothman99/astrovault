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

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.config_activation import fetch_config_for_instrument
from astrovault.declarations import (
    SURVEY_PROGRAM_STATUSES,
    SURVEY_PROGRAM_TRANSITIONS,
)
from astrovault.errors import refuse, state
from astrovault.instruments import require_mounted_instrument
from astrovault.registry_shapes import entity_shapes, inserter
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


_insert = inserter("survey_programs", "survey_program", enrich=enrich_program)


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
    field_code, telescope_code = v.require_codes(
        field_code=field_code,
        telescope_code=telescope_code,
    )
    instrument_code, config_code = v.optional_codes(
        instrument_code=instrument_code,
        config_code=config_code,
    )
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
            require_mounted_instrument(store, telescope_code, instrument_code)
        if config_code is not None:
            config = fetch_config_for_instrument(store, config_code, str(instrument_code))
            if config["status"] == "retired":
                raise state("config_retired", f"config {config_code} is retired")
        return _insert(
            store,
            values,
            actor,
            field=field_code,
            telescope=telescope_code,
            cadence_hours=values["cadence_hours"],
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


get_survey_program, list_survey_programs, set_survey_program_status = entity_shapes(
    "survey_programs",
    "survey_program",
    SURVEY_PROGRAM_STATUSES,
    SURVEY_PROGRAM_TRANSITIONS,
    ("code", "notes"),
    filters=(
        ("field_code", None),
        ("telescope_code", None),
        ("instrument_code", None),
        ("config_code", None),
    ),
    parent=("field_code", "survey_fields", "survey_field"),
    guard=_guard_program_activate,
    enrich=enrich_program,
)
