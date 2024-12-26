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
from astrovault import validation as v
from astrovault.coordinates import (
    DEC_MICROARCSEC_MAX,
    RA_MICROARCSEC_MAX,
    enrich_sky_position,
    parse_dec_microarcsec,
    parse_ra_microarcsec,
    resolve_axis_microarcsec,
)
from astrovault.declarations import (
    SURVEY_FIELD_PRIORITY_MAX,
    SURVEY_FIELD_PRIORITY_MIN,
    SURVEY_FIELD_STATUSES,
    SURVEY_FIELD_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store

MAX_RADIUS_ARCMIN_TENTHS = 108_000  # 180 degrees


def enrich_field(row: Row) -> Row:
    enrich_sky_position(row)
    row["radius_arcmin"] = v.format_tenths(int(row["radius_arcmin_tenths"]))
    return row


def create_survey_field(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    ra_deg: str | int | None = None,
    dec_deg: str | int | None = None,
    ra_sexagesimal: str | None = None,
    dec_sexagesimal: str | None = None,
    ra_microarcsec: int | None = None,
    dec_microarcsec: int | None = None,
    radius_arcmin: str | int | None = None,
    radius_arcmin_tenths: int | None = None,
    priority: int = 3,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        "active",
        name=v.require_text(name, "name", max_length=200),
        ra_microarcsec=resolve_axis_microarcsec(
            ra_deg,
            ra_sexagesimal,
            ra_microarcsec,
            field="ra",
            sexagesimal_parser=parse_ra_microarcsec,
            minimum=0,
            maximum=RA_MICROARCSEC_MAX,
        ),
        dec_microarcsec=resolve_axis_microarcsec(
            dec_deg,
            dec_sexagesimal,
            dec_microarcsec,
            field="dec",
            sexagesimal_parser=parse_dec_microarcsec,
            minimum=-DEC_MICROARCSEC_MAX,
            maximum=DEC_MICROARCSEC_MAX,
        ),
        radius_arcmin_tenths=v.parse_exact_bounded(
            radius_arcmin,
            radius_arcmin_tenths,
            v.parse_decimal_tenths,
            "radius_arcmin",
            minimum=1,
            maximum=MAX_RADIUS_ARCMIN_TENTHS,
        ),
        priority=v.require_int(
            priority,
            "priority",
            minimum=SURVEY_FIELD_PRIORITY_MIN,
            maximum=SURVEY_FIELD_PRIORITY_MAX,
        ),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "survey_fields", code, "survey_field")
        return insert_audited(
            store,
            "survey_fields",
            "survey_field",
            values,
            actor,
            priority=values["priority"],
            enrich=enrich_field,
        )


get_survey_field = getter("survey_fields", "survey_field", enrich_field)

list_survey_fields = lister(
    "survey_fields",
    SURVEY_FIELD_STATUSES,
    ("code", "name"),
    enrich=enrich_field,
)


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


set_survey_field_status = status_setter(
    "survey_fields",
    "survey_field",
    SURVEY_FIELD_STATUSES,
    SURVEY_FIELD_TRANSITIONS,
    guard=_guard_field_complete,
    enrich=enrich_field,
)
