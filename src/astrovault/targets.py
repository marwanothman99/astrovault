"""Observing targets: catalogue objects with exact sky coordinates.

A target's position may be given in decimal degrees or sexagesimal text
(never both, never neither); it is stored as decimal degrees and always
reported back in both forms. Retiring a target that is still planned on a
scheduled or in-progress run is refused, so a night plan cannot silently
lose an object.
"""

from __future__ import annotations

from collections.abc import Callable

from astrovault import registry_common as rc
from astrovault.coordinates import (
    format_dec_sexagesimal,
    format_ra_sexagesimal,
    parse_dec_sexagesimal,
    parse_ra_sexagesimal,
)
from astrovault.declarations_registry import (
    TARGET_OBJECT_TYPES,
    TARGET_STATUSES,
    TARGET_TRANSITIONS,
)
from astrovault.errors import conflict, refuse
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_float
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_choice,
    require_text,
)


def _coordinate(
    degrees: float | None,
    sexagesimal: str | None,
    *,
    field: str,
    parser: Callable[[str, str], float],
    minimum: float,
    maximum: float,
    maximum_exclusive: bool = False,
) -> float:
    if (degrees is None) == (sexagesimal is None):
        raise refuse(
            "ambiguous_coordinate" if degrees is not None else "coordinate_required",
            f"give exactly one of {field}_deg or {field} sexagesimal",
        )
    value = parser(sexagesimal, field) if sexagesimal is not None else degrees
    checked = require_float(value, f"{field}_deg", minimum=minimum, maximum=maximum)
    if maximum_exclusive and checked >= maximum:
        raise refuse("out_of_range", f"{field}_deg must be below {maximum}: {checked}")
    return checked


def _enrich(row: Row) -> Row:
    row["ra_sexagesimal"] = format_ra_sexagesimal(float(row["ra_deg"]))
    row["dec_sexagesimal"] = format_dec_sexagesimal(float(row["dec_deg"]))
    return row


_insert = inserter("targets", "target", enrich=_enrich)


def create_target(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    object_type: str,
    ra_deg: float | None = None,
    dec_deg: float | None = None,
    ra_sexagesimal: str | None = None,
    dec_sexagesimal: str | None = None,
    magnitude: float | None = None,
    notes: str = "",
    catalogue: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        name=require_text(name, "name"),
        ra_deg=_coordinate(
            ra_deg,
            ra_sexagesimal,
            field="ra",
            parser=parse_ra_sexagesimal,
            minimum=0.0,
            maximum=360.0,
            maximum_exclusive=True,
        ),
        dec_deg=_coordinate(
            dec_deg,
            dec_sexagesimal,
            field="dec",
            parser=parse_dec_sexagesimal,
            minimum=-90.0,
            maximum=90.0,
        ),
        magnitude=require_float(magnitude, "magnitude", minimum=-30.0, maximum=40.0)
        if magnitude is not None
        else None,
        object_type=require_choice(object_type, TARGET_OBJECT_TYPES, "object_type"),
        catalogue=optional_text(catalogue, "catalogue", max_length=200),
        notes=optional_text(notes, "notes"),
    )
    return _insert(store, values, actor, object_type=values["object_type"])


def _guard_target_retire(store: Store, target: Row, status: str) -> None:
    if status != "retired":
        return
    planned = store.query_one(
        "SELECT COUNT(*) AS n FROM run_targets rt "
        "JOIN observing_runs r ON r.code = rt.run_code "
        "WHERE rt.target_code = ? AND rt.status = 'planned' "
        "AND r.status IN ('scheduled', 'in_progress')",
        (target["code"],),
    )
    if planned and int(planned["n"]) > 0:
        raise conflict(
            "target_in_use", f"target {target['code']} is planned on {planned['n']} upcoming run(s)"
        )


get_target, list_targets, set_target_status = entity_shapes(
    "targets",
    "target",
    TARGET_STATUSES,
    TARGET_TRANSITIONS,
    ("code", "name", "catalogue"),
    filters=(("object_type", TARGET_OBJECT_TYPES),),
    guard=_guard_target_retire,
    enrich=_enrich,
)
