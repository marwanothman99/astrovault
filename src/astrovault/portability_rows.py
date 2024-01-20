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

from astrovault import validation as v
from astrovault.errors import ConflictError, ValidationError
from astrovault.portability_specs import EntitySpec, Field
from astrovault.store import Row, Store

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
            raise ValidationError(
                f"{field.name} must be an integer: {text!r}", code="invalid_integer"
            ) from None
    if field.kind in ("float", "opt_float"):
        try:
            number = float(text)
        except ValueError:
            raise ValidationError(
                f"{field.name} must be a number: {text!r}", code="invalid_number"
            ) from None
        if not math.isfinite(number):
            raise ValidationError(f"{field.name} must be finite: {text!r}", code="invalid_number")
        return number
    return text


def validate_value(field: Field, value: object) -> object:
    """Validate one present, non-null value; return its stored form."""
    if field.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise _type_error(field, value)
        return v.require_int(
            value,
            field.name,
            minimum=int(field.minimum) if field.minimum is not None else -(10**18),
            maximum=int(field.maximum) if field.maximum is not None else 10**18,
        )
    if field.kind in ("float", "opt_float"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _type_error(field, value)
        return v.require_float(
            float(value),
            field.name,
            minimum=field.minimum if field.minimum is not None else -1e18,
            maximum=field.maximum if field.maximum is not None else 1e18,
        )
    if field.kind not in _TEXT_KINDS or not isinstance(value, str):
        raise _type_error(field, value)
    if field.kind in ("code", "opt_code"):
        return v.require_code(value, field.name)
    if field.kind == "email":
        return v.require_email(value, field.name)
    if field.kind == "opt_email":
        return v.require_email(value, field.name) if value.strip() else ""
    if field.kind in ("choice", "status"):
        return v.require_choice(value, field.choices, field.name)
    if field.kind in ("date", "opt_date"):
        return v.parse_date(value, field.name).isoformat()
    if field.kind == "datetime":
        return v.format_datetime(v.parse_datetime(value, field.name))
    if field.kind == "opt_text":
        return v.optional_text(value, field.name, max_length=field.max_length)
    return v.require_text(value, field.name, max_length=field.max_length)


def _absent(field: Field) -> object:
    """Stored form of an absent/null optional field."""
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
        raise ValidationError("row must be an object", code="row_not_object")
    unknown = sorted(set(raw) - set(spec.columns))
    if unknown:
        raise ValidationError(
            f"unknown field(s) for {spec.name}: {', '.join(unknown)}", code="unknown_field"
        )
    values: Row = {}
    for field in spec.fields:
        value = raw.get(field.name)
        if value is None:
            if field.required:
                raise ValidationError(f"{field.name} is required", code="missing_field")
            values[field.name] = _absent(field)
        else:
            values[field.name] = validate_value(field, value)
    check_cross_field(spec, values)
    return values


def check_cross_field(spec: EntitySpec, values: Row) -> None:
    """Rules spanning fields of one row, mirroring the creators."""
    if spec.name == "cycles" and str(values["ends_on"]) < str(values["starts_on"]):
        raise ValidationError("ends_on is before starts_on", code="invalid_date_range")
    if spec.name == "calibration_plans":
        start, end = values["valid_from"], values["valid_until"]
        if start is not None and end is not None and str(end) < str(start):
            raise ValidationError("valid_until is before valid_from", code="invalid_date_range")
    if spec.name == "visitor_programs":
        v.parse_time_window(
            str(values["starts_at"]),
            str(values["ends_at"]),
            max_minutes=7 * 24 * 60,
            noun="visitor program",
        )
    if spec.name == "targets" and float(values["ra_deg"]) >= 360.0:
        raise ValidationError("ra_deg must be below 360", code="out_of_range")
    if spec.name == "instruments":
        mounted = values["status"] == "mounted"
        if mounted and not values["telescope_code"]:
            raise ValidationError(
                "a mounted instrument needs telescope_code", code="mount_without_telescope"
            )
        if not mounted and values["telescope_code"]:
            raise ValidationError(
                "telescope_code is set but status is not mounted",
                code="telescope_without_mount",
            )


def check_references(store: Store, spec: EntitySpec, values: Row) -> None:
    """Update path: every reference must resolve, uniques must hold."""
    for field in spec.fields:
        target = values.get(field.name)
        if field.ref is not None and target:
            table, label = field.ref
            if not store.exists(table, str(target)):
                raise ValidationError(
                    f"{field.name} references missing {label}: {target}",
                    code="reference_not_found",
                )
    if spec.name == "investigators":
        clash = store.query_one(
            "SELECT code FROM investigators WHERE email = ? AND code != ?",
            (values["email"], values["code"]),
        )
        if clash is not None:
            raise ConflictError(
                f"email {values['email']} already belongs to investigator {clash['code']}",
                code="email_taken",
            )
    if spec.name == "actors":
        clash = store.query_one(
            "SELECT code FROM actors WHERE name = ? AND code != ?",
            (values["name"], values["code"]),
        )
        if clash is not None:
            raise ConflictError(
                f"actor name already registered to {clash['code']}: {values['name']}",
                code="actor_name_exists",
            )
    if spec.name == "proposals":
        cycle = store.fetch("observing_cycles", str(values["cycle_code"]), "cycle")
        if int(values["requested_minutes"]) > int(cycle["max_requested_minutes"]):
            raise ValidationError(
                "requested_minutes exceeds the cycle cap", code="exceeds_cycle_cap"
            )
