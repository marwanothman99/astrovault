"""Row validation for import: types, coercion, and domain field rules.

One validator serves both import paths. A new row is validated here, then
created through the entity's domain creator (which re-validates and applies
cross-entity rules); an existing row under ``--update-existing`` is
validated here and written through the audited update path in
``portability_import``. Field rules in the spec mirror the creators'
ranges and vocabularies, so neither path can store what a creator refuses.
"""

from __future__ import annotations

import math

from astrovault.errors import ValidationError, conflict, refuse
from astrovault.portability_specs import EntitySpec, Field
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_date,
    parse_datetime,
    parse_time_window,
)
from astrovault.validation_numbers import (
    require_float,
    require_int,
)
from astrovault.validation_text import (
    optional_text,
    require_choice,
    require_code,
    require_email,
    require_text,
)

_TEXT_KINDS = (
    "text",
    "opt_text",
    "code",
    "opt_code",
    "email",
    "opt_email",
    "choice",
    "status",
    "date",
    "opt_date",
    "datetime",
)


def _type_error(field: Field, value: object) -> ValidationError:
    return ValidationError(
        f"{field.name} has the wrong type: {type(value).__name__}", code="invalid_field_type"
    )


def coerce_csv(field: Field, text: str) -> object:
    """CSV cell text to the field's Python type (empty means absent)."""
    if text == "":
        return None
    if field.kind == "int":
        try:
            return int(text, 10)
        except ValueError:
            raise refuse("invalid_integer", f"{field.name} must be an integer: {text!r}") from None
    if field.kind in ("float", "opt_float"):
        try:
            number = float(text)
        except ValueError:
            raise refuse("invalid_number", f"{field.name} must be a number: {text!r}") from None
        if not math.isfinite(number):
            raise refuse("invalid_number", f"{field.name} must be finite: {text!r}")
        return number
    return text


def validate_value(field: Field, value: object) -> object:
    """Validate one present, non-null value; return its stored form."""
    if field.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise _type_error(field, value)
        return require_int(
            value,
            field.name,
            minimum=int(field.minimum) if field.minimum is not None else -(10**18),
            maximum=int(field.maximum) if field.maximum is not None else 10**18,
        )
    if field.kind in ("float", "opt_float"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _type_error(field, value)
        return require_float(
            float(value),
            field.name,
            minimum=field.minimum if field.minimum is not None else -1e18,
            maximum=field.maximum if field.maximum is not None else 1e18,
        )
    if field.kind not in _TEXT_KINDS or not isinstance(value, str):
        raise _type_error(field, value)
    if field.kind in ("code", "opt_code"):
        return require_code(value, field.name)
    if field.kind == "email":
        return require_email(value, field.name)
    if field.kind == "opt_email":
        return require_email(value, field.name) if value.strip() else ""
    if field.kind in ("choice", "status"):
        return require_choice(value, field.choices, field.name)
    if field.kind in ("date", "opt_date"):
        return parse_date(value, field.name).isoformat()
    if field.kind == "datetime":
        return format_datetime(parse_datetime(value, field.name))
    if field.kind == "opt_text":
        return optional_text(value, field.name, max_length=field.max_length)
    return require_text(value, field.name, max_length=field.max_length)


def _absent(field: Field) -> object:
    """Stored form of an absent/null optional field."""
    if field.default is not None:
        return field.default
    if field.kind in ("opt_text", "opt_email"):
        return ""
    if field.kind == "status":
        return None
    if field.kind == "int":
        return 0
    return None


def validate_row(spec: EntitySpec, raw: object) -> Row:
    """Validate one bundle/CSV row into stored-form values.

    Unknown fields and missing required fields are typed row failures;
    absent optional fields take their stored default. Cross-field rules
    that need no database live in :func:`check_cross_field`.
    """
    if not isinstance(raw, dict):
        raise refuse("row_not_object", "row must be an object")
    unknown = sorted(set(raw) - set(spec.columns))
    if unknown:
        raise refuse("unknown_field", f"unknown field(s) for {spec.name}: {', '.join(unknown)}")
    values: Row = {}
    for field in spec.fields:
        value = raw.get(field.name)
        if value is None:
            if field.required:
                raise refuse("missing_field", f"{field.name} is required")
            values[field.name] = _absent(field)
        else:
            values[field.name] = validate_value(field, value)
    check_cross_field(spec, values)
    return values


def check_cross_field(spec: EntitySpec, values: Row) -> None:
    """Rules spanning fields of one row, mirroring the creators."""
    if spec.name == "cycles" and str(values["ends_on"]) < str(values["starts_on"]):
        raise refuse("invalid_date_range", "ends_on is before starts_on")
    if spec.name == "calibration_plans":
        start, end = values["valid_from"], values["valid_until"]
        if start is not None and end is not None and str(end) < str(start):
            raise refuse("invalid_date_range", "valid_until is before valid_from")
    if spec.name == "visitor_programs":
        parse_time_window(
            str(values["starts_at"]),
            str(values["ends_at"]),
            max_minutes=7 * 24 * 60,
            noun="visitor program",
        )
    if spec.name == "targets" and float(values["ra_deg"]) >= 360.0:
        raise refuse("out_of_range", "ra_deg must be below 360")
    if spec.name == "instruments":
        mounted = values["status"] == "mounted"
        if mounted and not values["telescope_code"]:
            raise refuse("mount_without_telescope", "a mounted instrument needs telescope_code")
        if not mounted and values["telescope_code"]:
            raise refuse(
                "telescope_without_mount", "telescope_code is set but status is not mounted"
            )


def check_references(store: Store, spec: EntitySpec, values: Row) -> None:
    """Update path: every reference must resolve, uniques must hold."""
    for field in spec.fields:
        target = values.get(field.name)
        if field.ref is not None and target:
            table, label = field.ref
            if not store.exists(table, str(target)):
                raise refuse(
                    "reference_not_found", f"{field.name} references missing {label}: {target}"
                )
    if spec.name == "investigators":
        clash = store.query_one(
            "SELECT code FROM investigators WHERE email = ? AND code != ?",
            (values["email"], values["code"]),
        )
        if clash is not None:
            raise conflict(
                "email_taken",
                f"email {values['email']} already belongs to investigator {clash['code']}",
            )
    if spec.name == "actors":
        clash = store.query_one(
            "SELECT code FROM actors WHERE name = ? AND code != ?", (values["name"], values["code"])
        )
        if clash is not None:
            raise conflict(
                "actor_name_exists",
                f"actor name already registered to {clash['code']}: {values['name']}",
            )
    if spec.name == "proposals":
        cycle = store.fetch("observing_cycles", str(values["cycle_code"]), "cycle")
        if int(values["requested_minutes"]) > int(cycle["max_requested_minutes"]):
            raise refuse("exceeds_cycle_cap", "requested_minutes exceeds the cycle cap")
