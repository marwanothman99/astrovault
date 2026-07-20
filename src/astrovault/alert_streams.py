"""Alert streams: declared feeds with dedupe and filter rules.

One row is one feed an operator has chosen to trust enough to
ingest: its source kind, wire format, dedupe window and radius,
and the filter rules triage applies to every packet. Source
and format are identity -- changing either would rewrite what
past packets meant -- so update corrects the name, dedupe
settings, rules, and notes only. Rules are nullable column by
column: an absent rule does not constrain, and ``clear_rules``
on update removes every rule at once (the explicit act a
half-cleared rule set would otherwise hide). A magnitude or
declination window whose ends cross is refused at declaration
time, not discovered packet by packet at triage.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_microlensing as vm
from astrovault.coordinates import format_degrees_microarcsec, parse_degrees_microarcsec
from astrovault.errors import refuse
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store

RULE_FIELDS = (
    "min_score_bps",
    "magnitude_min",
    "magnitude_min_milli",
    "magnitude_max",
    "magnitude_max_milli",
    "galactic_latitude_min_deg",
    "galactic_latitude_min_milli_deg",
    "dec_min_deg",
    "dec_min_microarcsec",
    "dec_max_deg",
    "dec_max_microarcsec",
)


def flag_value(value: bool | int | None, field: str, *, default: int) -> int:
    """One 0/1 flag from a bool or integer spelling, or refuse."""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    return vn.require_int(value, field, minimum=0, maximum=1)


def enrich_stream(row: Row) -> Row:
    """Decimal spellings beside the stored exact rule integers."""
    row["auto_promote_enabled"] = bool(row["auto_promote"])
    score = row["min_score_bps"]
    row["min_score_percent"] = vn.format_milli(int(score) * 10) if score is not None else None
    for bound in ("magnitude_min", "magnitude_max"):
        value = row[f"{bound}_milli"]
        row[bound] = vn.format_milli(int(value)) if value is not None else None
    latitude = row["galactic_latitude_min_milli_deg"]
    row["galactic_latitude_min_deg"] = (
        vn.format_milli(int(latitude)) if latitude is not None else None
    )
    for bound in ("dec_min", "dec_max"):
        value = row[f"{bound}_microarcsec"]
        row[f"{bound}_deg"] = format_degrees_microarcsec(int(value)) if value is not None else None
    return row


_insert = inserter("alert_streams", "alert_stream", enrich=enrich_stream)
get_stream, list_streams, set_stream_status = entity_shapes(
    "alert_streams",
    "alert_stream",
    vm.STREAM_STATUSES,
    vm.STREAM_TRANSITIONS,
    ("code", "name"),
    enrich=enrich_stream,
    filters=(("source", vm.STREAM_SOURCES), ("format", vm.STREAM_FORMATS)),
)


def _optional_milli(
    text: str | int | None, exact: int | None, field: str, minimum: int, maximum: int
) -> int | None:
    if text is None and exact is None:
        return None
    return vn.parse_exact_bounded(
        text, exact, vn.parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def _optional_dec(text: str | int | None, exact: int | None, field: str) -> int | None:
    if text is None and exact is None:
        return None
    if text is not None and exact is not None:
        raise refuse(
            "ambiguous_quantity", f"give only one of {field} as decimal text or exact units"
        )
    value = exact if exact is not None else parse_degrees_microarcsec(text, field)
    return vn.require_int(value, field, minimum=-324_000_000_000, maximum=324_000_000_000)


def _rule_values(inputs: Mapping[str, object]) -> dict[str, object]:
    """Declared filter rules from decimal-or-exact spellings."""
    unknown = sorted(set(inputs) - set(RULE_FIELDS))
    if unknown:
        raise refuse("unknown_rule_field", f"unknown rule fields: {', '.join(unknown)}")

    def text(name: str) -> str | int | None:
        value = inputs.get(name)
        if value is not None and not isinstance(value, str | int):
            raise refuse("invalid_decimal", f"{name} must be decimal text")
        return value

    def exact(name: str) -> int | None:
        value = inputs.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise refuse("invalid_integer", f"{name} must be an integer")
        return value

    values: dict[str, object] = {
        "min_score_bps": (
            None
            if inputs.get("min_score_bps") is None
            else vn.require_int(
                exact("min_score_bps"),
                "min_score_bps",
                minimum=vm.MIN_SCORE_BPS,
                maximum=vm.MAX_SCORE_BPS,
            )
        ),
        "magnitude_min_milli": _optional_milli(
            text("magnitude_min"),
            exact("magnitude_min_milli"),
            "magnitude_min",
            vm.MIN_MAGNITUDE_MILLI,
            vm.MAX_MAGNITUDE_MILLI,
        ),
        "magnitude_max_milli": _optional_milli(
            text("magnitude_max"),
            exact("magnitude_max_milli"),
            "magnitude_max",
            vm.MIN_MAGNITUDE_MILLI,
            vm.MAX_MAGNITUDE_MILLI,
        ),
        "galactic_latitude_min_milli_deg": _optional_milli(
            text("galactic_latitude_min_deg"),
            exact("galactic_latitude_min_milli_deg"),
            "galactic_latitude_min_deg",
            vm.MIN_GALACTIC_LATITUDE_MIN_MILLI_DEG,
            vm.MAX_GALACTIC_LATITUDE_MIN_MILLI_DEG,
        ),
        "dec_min_microarcsec": _optional_dec(
            text("dec_min_deg"), exact("dec_min_microarcsec"), "dec_min"
        ),
        "dec_max_microarcsec": _optional_dec(
            text("dec_max_deg"), exact("dec_max_microarcsec"), "dec_max"
        ),
    }
    _require_window(values, "magnitude_min_milli", "magnitude_max_milli", "magnitude")
    _require_window(values, "dec_min_microarcsec", "dec_max_microarcsec", "declination")
    return values


def _require_window(values: dict[str, object], low: str, high: str, label: str) -> None:
    low_value, high_value = values[low], values[high]
    if isinstance(low_value, int) and isinstance(high_value, int) and low_value > high_value:
        raise refuse("inverted_window", f"{label} minimum exceeds its maximum")


def create_stream(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    source: str,
    stream_format: str,
    dedupe_window_hours: int = vm.DEFAULT_DEDUPE_WINDOW_HOURS,
    dedupe_radius_arcsec: int = vm.DEFAULT_DEDUPE_RADIUS_ARCSEC,
    auto_promote: bool | int = 0,
    notes: str = "",
    **rules: object,
) -> Row:
    """Declare one alert stream with its rules, audited."""
    actor, code = vt.require_actor_code(actor, code)
    values = coded_values(
        code,
        status="active",
        name=vt.require_text(name, "name", max_length=200),
        source=vt.require_choice(source, vm.STREAM_SOURCES, "source"),
        format=vt.require_choice(stream_format, vm.STREAM_FORMATS, "format"),
        dedupe_window_hours=vn.require_int(
            dedupe_window_hours,
            "dedupe_window_hours",
            minimum=vm.MIN_DEDUPE_WINDOW_HOURS,
            maximum=vm.MAX_DEDUPE_WINDOW_HOURS,
        ),
        dedupe_radius_arcsec=vn.require_int(
            dedupe_radius_arcsec,
            "dedupe_radius_arcsec",
            minimum=vm.MIN_DEDUPE_RADIUS_ARCSEC,
            maximum=vm.MAX_DEDUPE_RADIUS_ARCSEC,
        ),
        auto_promote=flag_value(auto_promote, "auto_promote", default=0),
        notes=vt.optional_text(notes, "notes"),
        **_rule_values(rules),
    )
    with store.transaction():
        return _insert(store, values, actor, source=values["source"], format=values["format"])


def update_stream(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    dedupe_window_hours: int | None = None,
    dedupe_radius_arcsec: int | None = None,
    auto_promote: bool | int | None = None,
    clear_rules: bool = False,
    notes: str | None = None,
    **rules: object,
) -> Row:
    """Correct dedupe settings or replace the rule set as a whole.

    Giving any rule field replaces every rule: fields not stated
    become unconstrained, so the stored set is always exactly
    the set the operator last declared.
    """
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name", max_length=200)
    if dedupe_window_hours is not None:
        changes["dedupe_window_hours"] = vn.require_int(
            dedupe_window_hours,
            "dedupe_window_hours",
            minimum=vm.MIN_DEDUPE_WINDOW_HOURS,
            maximum=vm.MAX_DEDUPE_WINDOW_HOURS,
        )
    if dedupe_radius_arcsec is not None:
        changes["dedupe_radius_arcsec"] = vn.require_int(
            dedupe_radius_arcsec,
            "dedupe_radius_arcsec",
            minimum=vm.MIN_DEDUPE_RADIUS_ARCSEC,
            maximum=vm.MAX_DEDUPE_RADIUS_ARCSEC,
        )
    if auto_promote is not None:
        changes["auto_promote"] = flag_value(auto_promote, "auto_promote", default=0)
    stated = {key: value for key, value in rules.items() if value is not None}
    if clear_rules and stated:
        raise refuse("ambiguous_rules", "give either rule fields or clear_rules, not both")
    if clear_rules:
        changes.update(dict.fromkeys(_rule_values({}), None))
    elif stated or set(rules) - set(RULE_FIELDS):
        changes.update(_rule_values(rules))
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("alert_streams", code, "alert_stream")
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "alert_stream.update",
            {"fields": sorted(changes)},
            table="alert_streams",
            label="alert_stream",
        )
        return enrich_stream(row)
