"""Observing targets: catalogue objects with exact sky coordinates.

A target's position may be given in decimal degrees or sexagesimal text
(never both, never neither); it is stored as decimal degrees and always
reported back in both forms. Retiring a target that is still planned on a
scheduled or in-progress run is refused, so a night plan cannot silently
lose an object.
"""

from __future__ import annotations

from collections.abc import Callable

from astrovault.coordinates import (
    format_dec_sexagesimal,
    format_ra_sexagesimal,
    parse_dec_sexagesimal,
    parse_ra_sexagesimal,
)
from astrovault.declarations import TARGET_OBJECT_TYPES, TARGET_STATUSES, TARGET_TRANSITIONS
from astrovault.errors import ConflictError, ValidationError
from astrovault.registry_common import Page, ensure_absent, list_entities, now_text, set_status
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_float,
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
        raise ValidationError(
            f"give exactly one of {field}_deg or {field} sexagesimal",
            code="ambiguous_coordinate" if degrees is not None else "coordinate_required",
        )
    value = parser(sexagesimal, field) if sexagesimal is not None else degrees
    checked = require_float(value, f"{field}_deg", minimum=minimum, maximum=maximum)
    if maximum_exclusive and checked >= maximum:
        raise ValidationError(
            f"{field}_deg must be below {maximum}: {checked}", code="out_of_range"
        )
    return checked


def _enrich(row: Row) -> Row:
    row["ra_sexagesimal"] = format_ra_sexagesimal(float(row["ra_deg"]))
    row["dec_sexagesimal"] = format_dec_sexagesimal(float(row["dec_deg"]))
    return row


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
    catalogue: str = "",
    notes: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    values = (
        code,
        require_text(name, "name"),
        _coordinate(
            ra_deg,
            ra_sexagesimal,
            field="ra",
            parser=parse_ra_sexagesimal,
            minimum=0.0,
            maximum=360.0,
            maximum_exclusive=True,
        ),
        _coordinate(
            dec_deg,
            dec_sexagesimal,
            field="dec",
            parser=parse_dec_sexagesimal,
            minimum=-90.0,
            maximum=90.0,
        ),
        (
            require_float(magnitude, "magnitude", minimum=-30.0, maximum=40.0)
            if magnitude is not None
            else None
        ),
        require_choice(object_type, TARGET_OBJECT_TYPES, "object_type"),
        optional_text(catalogue, "catalogue", max_length=200),
        optional_text(notes, "notes"),
    )
    with store.transaction():
        ensure_absent(store, "targets", code, "target")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO targets(code, name, ra_deg, dec_deg, magnitude, object_type, "
            "catalogue, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "target.create", "target", code, {"object_type": values[5]})
        return _enrich(store.fetch("targets", code, "target"))


def get_target(store: Store, code: str) -> Row:
    return _enrich(store.fetch("targets", require_code(code), "target"))


def list_targets(
    store: Store, *, object_type: str | None = None, page: Page | None = None
) -> tuple[list[Row], int]:
    if object_type is not None:
        object_type = require_choice(object_type, TARGET_OBJECT_TYPES, "object_type")
    rows, total = list_entities(
        store,
        "targets",
        statuses=TARGET_STATUSES,
        search_columns=("code", "name", "catalogue"),
        page=page,
        equality=("object_type", object_type),
    )
    return [_enrich(row) for row in rows], total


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
        raise ConflictError(
            f"target {target['code']} is planned on {planned['n']} upcoming run(s)",
            code="target_in_use",
        )


def set_target_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    row = set_status(
        store,
        actor=actor,
        table="targets",
        label="target",
        code=code,
        status=status,
        statuses=TARGET_STATUSES,
        transitions=TARGET_TRANSITIONS,
        audit_action="target.status",
        guard=_guard_target_retire,
    )
    return _enrich(row)
