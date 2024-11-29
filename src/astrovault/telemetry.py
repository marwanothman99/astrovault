"""Telemetry channels and readings with threshold alerting.

A channel scopes to a site, telescope, or instrument (the shared
``AssetScope``) and declares a unit, a valid range, optional warn/crit
low/high thresholds, and a sampling period — all values exact integer
milli-units of the unit, entered as decimal text. A reading outside
the valid range is refused typed and never stored; a reading strictly
beyond a threshold breaches (exactly at a threshold does not), is
stored ``suspect`` if it arrived ``good``, and opens or updates the
deduped alert for its channel and severity unless its quality is
``bad``. Aggregates are one set-based query; the mean is the exact
integer sum over count, rounded half-even to milli-units.
"""

from __future__ import annotations

from astrovault import alerts as alert_domain
from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    ASSET_SCOPES,
    BREACH_LEVELS,
    TELEMETRY_CHANNEL_STATUSES,
    TELEMETRY_CHANNEL_TRANSITIONS,
    TELEMETRY_QUALITIES,
    TELEMETRY_UNITS,
)
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import child_lister, getter, insert_audited, lister, status_setter
from astrovault.safety_common import AssetScope, require_scope_asset
from astrovault.store import Row, Store

MAX_VALUE_MILLI = 10**15
_THRESHOLD_FIELDS = ("crit_low", "warn_low", "warn_high", "crit_high")


def _milli(text: str | int | None, exact: int | None, field: str) -> int | None:
    """One optional milli quantity as decimal text or exact milli-units."""
    if text is None and exact is None:
        return None
    return v.parse_exact_bounded(
        text,
        exact,
        v.parse_decimal_milli,
        field,
        minimum=-MAX_VALUE_MILLI,
        maximum=MAX_VALUE_MILLI,
    )


def enrich_channel(row: Row) -> Row:
    """Attach exact decimal text beside every stored milli quantity."""
    for field in ("min_value", "max_value", *_THRESHOLD_FIELDS):
        stored = row[f"{field}_milli"]
        row[field] = v.format_milli(int(stored)) if stored is not None else None
    return row


def enrich_reading(row: Row) -> Row:
    row["value"] = v.format_milli(int(row["value_milli"]))
    return row


def create_channel(
    store: Store,
    *,
    actor: str,
    code: str,
    scope: AssetScope,
    name: str,
    unit: str,
    min_value: str | int | None = None,
    max_value: str | int | None = None,
    min_value_milli: int | None = None,
    max_value_milli: int | None = None,
    warn_low: str | int | None = None,
    warn_high: str | int | None = None,
    crit_low: str | int | None = None,
    crit_high: str | int | None = None,
    warn_low_milli: int | None = None,
    warn_high_milli: int | None = None,
    crit_low_milli: int | None = None,
    crit_high_milli: int | None = None,
    sampling_seconds: int = 60,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    low = _milli(min_value, min_value_milli, "min_value")
    high = _milli(max_value, max_value_milli, "max_value")
    if low is None or high is None:
        raise refuse("blank_field", "min_value and max_value are required")
    thresholds = {
        "crit_low": _milli(crit_low, crit_low_milli, "crit_low"),
        "warn_low": _milli(warn_low, warn_low_milli, "warn_low"),
        "warn_high": _milli(warn_high, warn_high_milli, "warn_high"),
        "crit_high": _milli(crit_high, crit_high_milli, "crit_high"),
    }
    ordered = [low, *(thresholds[f] for f in _THRESHOLD_FIELDS), high]
    present = [value for value in ordered if value is not None]
    if low >= high or present != sorted(present):
        raise refuse(
            "invalid_thresholds",
            "thresholds must satisfy min <= crit_low <= warn_low <= warn_high "
            f"<= crit_high <= max with min < max: {present}",
        )
    values = rc.coded_values(
        code,
        "active",
        scope_type=scope.scope_type,
        scope_code=scope.scope_code,
        name=v.require_text(name, "name", max_length=200),
        unit=v.require_choice(unit, TELEMETRY_UNITS, "unit"),
        min_value_milli=low,
        max_value_milli=high,
        **{f"{field}_milli": thresholds[field] for field in _THRESHOLD_FIELDS},
        sampling_seconds=v.require_int(
            sampling_seconds, "sampling_seconds", minimum=1, maximum=86_400
        ),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "telemetry_channels", code, "telemetry_channel")
        require_scope_asset(store, scope)
        return insert_audited(
            store,
            "telemetry_channels",
            "telemetry_channel",
            values,
            actor,
            scope=scope.key,
            unit=values["unit"],
            enrich=enrich_channel,
        )


get_channel = getter("telemetry_channels", "telemetry_channel", enrich_channel)

list_channels = lister(
    "telemetry_channels",
    TELEMETRY_CHANNEL_STATUSES,
    ("code", "name", "scope_code"),
    filters=(
        ("scope_type", ASSET_SCOPES),
        ("scope_code", None),
        ("unit", TELEMETRY_UNITS),
    ),
    enrich=enrich_channel,
)

set_channel_status = status_setter(
    "telemetry_channels",
    "telemetry_channel",
    TELEMETRY_CHANNEL_STATUSES,
    TELEMETRY_CHANNEL_TRANSITIONS,
    enrich=enrich_channel,
)


def breach_level(channel: Row, value_milli: int) -> str:
    """Highest severity a value breaches: strictly beyond a threshold."""
    crit_low, crit_high = channel["crit_low_milli"], channel["crit_high_milli"]
    warn_low, warn_high = channel["warn_low_milli"], channel["warn_high_milli"]
    if (crit_low is not None and value_milli < int(crit_low)) or (
        crit_high is not None and value_milli > int(crit_high)
    ):
        return "crit"
    if (warn_low is not None and value_milli < int(warn_low)) or (
        warn_high is not None and value_milli > int(warn_high)
    ):
        return "warn"
    return "none"


def record_reading_in_txn(
    store: Store,
    *,
    actor: str,
    channel_code: str,
    recorded_at: str,
    value: str | int | None = None,
    value_milli: int | None = None,
    quality: str = "good",
) -> Row:
    """Record one reading inside the caller's transaction (bulk ingest)."""
    channel_code = v.require_code(channel_code, "channel_code")
    recorded = v.format_datetime(v.parse_datetime(recorded_at, "recorded_at"))
    milli = _milli(value, value_milli, "value")
    if milli is None:
        raise refuse("blank_field", "value is required")
    quality = v.require_choice(quality, TELEMETRY_QUALITIES, "quality")
    channel = store.fetch("telemetry_channels", channel_code, "telemetry_channel")
    if channel["status"] != "active":
        raise state(
            "telemetry_channel_retired",
            f"telemetry channel {channel_code} is retired; it takes no readings",
        )
    if milli < int(channel["min_value_milli"]) or milli > int(channel["max_value_milli"]):
        raise refuse(
            "telemetry_value_out_of_range",
            f"value {v.format_milli(milli)} is outside channel {channel_code} valid range "
            f"{v.format_milli(int(channel['min_value_milli']))}.."
            f"{v.format_milli(int(channel['max_value_milli']))} {channel['unit']}",
        )
    duplicate = store.query_one(
        "SELECT id FROM telemetry_readings WHERE channel_code = ? AND recorded_at = ?",
        (channel_code, recorded),
    )
    if duplicate is not None:
        raise conflict(
            "telemetry_reading_exists",
            f"channel {channel_code} already has a reading at {recorded}",
        )
    level = breach_level(channel, milli)
    stored_quality = "suspect" if level != "none" and quality == "good" else quality
    reading_id = rc.insert_row(
        store,
        "telemetry_readings",
        {
            "channel_code": channel_code,
            "recorded_at": recorded,
            "value_milli": milli,
            "quality": stored_quality,
            "breach_level": level,
        },
        stamp_updated=False,
    )
    store.audit(
        actor,
        "telemetry.record",
        "telemetry_reading",
        str(reading_id),
        channel=channel_code,
        recorded_at=recorded,
        value_milli=milli,
        quality=stored_quality,
        breach_level=level,
    )
    row = store.query_one("SELECT * FROM telemetry_readings WHERE id = ?", (reading_id,))
    assert row is not None  # noqa: S101 - just inserted in this transaction
    result = enrich_reading(row)
    result["alert_code"] = None
    result["alert_created"] = False
    if level != "none" and stored_quality != "bad":
        alert, created = alert_domain.record_breach(
            store,
            actor=actor,
            channel=channel,
            severity=level,
            recorded_at=recorded,
            value_milli=milli,
            reading_id=reading_id,
        )
        result["alert_code"] = alert["code"]
        result["alert_created"] = created
    return result


def record_reading(
    store: Store,
    *,
    actor: str,
    channel_code: str,
    recorded_at: str,
    value: str | int | None = None,
    value_milli: int | None = None,
    quality: str = "good",
) -> Row:
    """Record one reading and any alert it raises, atomically."""
    actor = v.require_actor(actor)
    with store.transaction():
        return record_reading_in_txn(
            store,
            actor=actor,
            channel_code=channel_code,
            recorded_at=recorded_at,
            value=value,
            value_milli=value_milli,
            quality=quality,
        )


list_readings = child_lister(
    "telemetry_readings",
    "recorded_at DESC, id DESC",
    (
        ("channel_code", None),
        ("quality", TELEMETRY_QUALITIES),
        ("breach_level", BREACH_LEVELS),
    ),
    parent=("channel_code", "telemetry_channels", "telemetry_channel"),
    enrich=enrich_reading,
)
