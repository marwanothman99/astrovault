"""Survey fields: named sky areas a cadence program revisits.

The centre is exact integer micro-arcseconds (decimal-degree text,
sexagesimal text, or integer micro-arcseconds — exactly one spelling
per axis, see ``coordinates.resolve_axis_microarcsec``); the radius is
integer tenths of an arcminute, entered as decimal text (``12.5``) or
exact tenths. Priority is an integer rank 1 (highest) to 5. A field
cannot be completed while it still has draft/active/paused programs:
finish or cancel those first, so a survey cannot silently lose its
field definition mid-program.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.coordinates import SkyPosition, enrich_sky_position, resolve_sky_position
from astrovault.declarations_engineering import (
    SURVEY_FIELD_PRIORITY_MAX,
    SURVEY_FIELD_PRIORITY_MIN,
    SURVEY_FIELD_STATUSES,
    SURVEY_FIELD_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import (
    format_tenths,
    parse_decimal_tenths,
    parse_exact_bounded,
    require_int,
)
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_text,
)

MAX_RADIUS_ARCMIN_TENTHS = 108_000  # 180 degrees


def enrich_field(row: Row) -> Row:
    enrich_sky_position(row)
    row["radius_arcmin"] = format_tenths(int(row["radius_arcmin_tenths"]))
    return row


_insert = inserter("survey_fields", "survey_field", enrich=enrich_field)


def create_survey_field(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    position: SkyPosition,
    radius_arcmin: str | int | None = None,
    radius_arcmin_tenths: int | None = None,
    notes: str = "",
    priority: int = 3,
) -> Row:
    actor, code = require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        name=require_text(name, "name", max_length=200),
        **resolve_sky_position(position),  # type: ignore[arg-type]
        radius_arcmin_tenths=parse_exact_bounded(
            radius_arcmin,
            radius_arcmin_tenths,
            parse_decimal_tenths,
            "radius_arcmin",
            minimum=1,
            maximum=MAX_RADIUS_ARCMIN_TENTHS,
        ),
        priority=require_int(
            priority,
            "priority",
            minimum=SURVEY_FIELD_PRIORITY_MIN,
            maximum=SURVEY_FIELD_PRIORITY_MAX,
        ),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        return _insert(store, values, actor, priority=values["priority"])


def _guard_field_complete(store: Store, field: Row, status: str) -> None:
    if status != "completed":
        return
    live = store.query_one(
        "SELECT COUNT(*) AS n FROM survey_programs WHERE field_code = ? "
        "AND status IN ('draft', 'active', 'paused')",
        (field["code"],),
    )
    if live and int(live["n"]) > 0:
        raise conflict(
            "survey_field_in_use",
            f"survey field {field['code']} still has {live['n']} unfinished program(s)",
        )


get_survey_field, list_survey_fields, set_survey_field_status = entity_shapes(
    "survey_fields",
    "survey_field",
    SURVEY_FIELD_STATUSES,
    SURVEY_FIELD_TRANSITIONS,
    ("code", "name"),
    guard=_guard_field_complete,
    enrich=enrich_field,
)
