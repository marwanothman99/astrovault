"""Instrument configurations: versioned detector setups per instrument.

A configuration names one way an instrument is set up (kind, filter,
grating, readout mode, binning, exact gain in milli-units, and an
optional default exposure length). Versions are unique per instrument
and name and only increase: creating a configuration with an existing
name takes the next version, and an explicit version must exceed every
existing one. Drafts may be edited; active and retired configurations
are immutable — change means a new version, so exposures recorded
against a configuration keep meaning what they meant.

Activating a configuration retires the previously active configuration
for the same instrument and kind in the same transaction (the partial
unique index in migration 10 is the backstop), so there is never a
moment with two active imaging setups, nor one with none after an
activation that reported success. A retired configuration may be
re-activated to roll back, retiring the incumbent the same way.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    CONFIG_KINDS,
    CONFIG_STATUSES,
    EXPOSURE_FILTERS,
    READOUT_MODES,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.registry_shapes import getter, lister
from astrovault.store import Row, Store

MAX_GAIN_MILLI = 1_000_000
MAX_VERSION = 1_000_000


def enrich_config(row: Row) -> Row:
    """Attach exact gain text and binning label beside the integers."""
    row["gain"] = v.format_milli(int(row["gain_milli"]))
    row["binning"] = f"{row['binning_x']}x{row['binning_y']}"
    return row


def _gain(gain: str | int | None, gain_milli: int | None) -> int:
    milli = v.resolve_exact_unit(gain, gain_milli, v.parse_decimal_milli, "gain", default=1000)
    return v.require_int(milli, "gain_milli", minimum=1, maximum=MAX_GAIN_MILLI)


def _fields(
    *,
    filter_name: str | None,
    grating: str,
    readout_mode: str,
    binning_x: int,
    binning_y: int,
    default_exposure_seconds: int | None,
    notes: str,
) -> dict[str, object]:
    return {
        "filter_name": v.optional_choice(filter_name, EXPOSURE_FILTERS, "filter"),
        "grating": v.optional_text(grating, "grating", max_length=100),
        "readout_mode": v.require_choice(readout_mode, READOUT_MODES, "readout_mode"),
        "binning_x": v.require_int(binning_x, "binning_x", minimum=1, maximum=8),
        "binning_y": v.require_int(binning_y, "binning_y", minimum=1, maximum=8),
        "default_exposure_seconds": v.optional_int(
            default_exposure_seconds,
            "default_exposure_seconds",
            minimum=1,
            maximum=86_400,
        ),
        "notes": v.optional_text(notes, "notes"),
    }


def _next_version(store: Store, instrument_code: str, name: str) -> int:
    row = store.query_one(
        "SELECT COALESCE(MAX(version), 0) AS top FROM instrument_configs "
        "WHERE instrument_code = ? AND name = ?",
        (instrument_code, name),
    )
    return int(row["top"]) + 1 if row else 1


def create_config(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    name: str,
    kind: str,
    filter_name: str | None = None,
    grating: str = "",
    readout_mode: str = "slow",
    binning_x: int = 1,
    binning_y: int = 1,
    gain: str | int | None = None,
    gain_milli: int | None = None,
    default_exposure_seconds: int | None = None,
    version: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    instrument_code = v.require_code(instrument_code, "instrument_code")
    values: dict[str, object] = {
        "code": code,
        "instrument_code": instrument_code,
        "name": v.require_text(name, "name", max_length=200),
        "kind": v.require_choice(kind, CONFIG_KINDS, "kind"),
        "gain_milli": _gain(gain, gain_milli),
        "status": "draft",
        **_fields(
            filter_name=filter_name,
            grating=grating,
            readout_mode=readout_mode,
            binning_x=binning_x,
            binning_y=binning_y,
            default_exposure_seconds=default_exposure_seconds,
            notes=notes,
        ),
    }
    explicit = v.optional_int(version, "version", minimum=1, maximum=MAX_VERSION)
    with store.transaction():
        rc.ensure_absent(store, "instrument_configs", code, "config")
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["status"] == "retired":
            raise StateError(
                f"instrument {instrument_code} is retired; it takes no new configs",
                code="instrument_retired",
            )
        next_version = _next_version(store, instrument_code, str(values["name"]))
        if explicit is not None and explicit < next_version:
            raise ConflictError(
                f"version {explicit} does not exceed existing versions of "
                f"{values['name']!r} on {instrument_code} (next is {next_version})",
                code="config_version_not_increasing",
            )
        values["version"] = explicit if explicit is not None else next_version
        rc.insert_row(store, "instrument_configs", values)
        store.audit(
            actor,
            "config.create",
            "config",
            code,
            {
                "instrument": instrument_code,
                "kind": values["kind"],
                "name": values["name"],
                "version": values["version"],
            },
        )
        return enrich_config(store.fetch("instrument_configs", code, "config"))


get_config = getter("instrument_configs", "config", enrich_config)

list_configs = lister(
    "instrument_configs",
    CONFIG_STATUSES,
    ("code", "name", "grating"),
    filters=(
        ("instrument_code", None),
        ("kind", CONFIG_KINDS),
    ),
    enrich=enrich_config,
)


def update_config(
    store: Store,
    *,
    actor: str,
    code: str,
    filter_name: str | None = None,
    grating: str | None = None,
    readout_mode: str | None = None,
    binning_x: int | None = None,
    binning_y: int | None = None,
    gain: str | int | None = None,
    gain_milli: int | None = None,
    default_exposure_seconds: int | None = None,
    notes: str | None = None,
) -> Row:
    """Edit a draft configuration; active/retired rows are immutable.

    ``None`` leaves a field unchanged; an empty filter or grating
    clears it. Giving neither gain spelling leaves the gain alone.
    """
    actor, code = v.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if filter_name is not None:
        changes["filter_name"] = (
            None if filter_name == "" else v.require_choice(filter_name, EXPOSURE_FILTERS, "filter")
        )
    if grating is not None:
        changes["grating"] = v.optional_text(grating, "grating", max_length=100)
    if readout_mode is not None:
        changes["readout_mode"] = v.require_choice(readout_mode, READOUT_MODES, "readout_mode")
    for field, value in (("binning_x", binning_x), ("binning_y", binning_y)):
        if value is not None:
            changes[field] = v.require_int(value, field, minimum=1, maximum=8)
    if gain is not None or gain_milli is not None:
        changes["gain_milli"] = _gain(gain, gain_milli)
    if default_exposure_seconds is not None:
        changes["default_exposure_seconds"] = v.require_int(
            default_exposure_seconds,
            "default_exposure_seconds",
            minimum=1,
            maximum=86_400,
        )
    if notes is not None:
        changes["notes"] = v.optional_text(notes, "notes")
    if not changes:
        raise ValidationError("nothing to update", code="no_changes")
    with store.transaction():
        config = store.fetch("instrument_configs", code, "config")
        if config["status"] != "draft":
            raise StateError(
                f"config {code} is {config['status']}; only drafts can be edited, "
                "create a new version instead",
                code="config_not_draft",
            )
        rc.update_row(store, "instrument_configs", code, changes)
        store.audit(actor, "config.update", "config", code, {"fields": sorted(changes)})
        return enrich_config(store.fetch("instrument_configs", code, "config"))


def new_config_version(
    store: Store,
    *,
    actor: str,
    code: str,
    new_code: str,
    filter_name: str | None = None,
    grating: str | None = None,
    readout_mode: str | None = None,
    binning_x: int | None = None,
    binning_y: int | None = None,
    gain: str | int | None = None,
    gain_milli: int | None = None,
    default_exposure_seconds: int | None = None,
    notes: str | None = None,
) -> Row:
    """Clone a configuration as the next draft version of its name."""
    actor, code = v.require_actor_code(actor, code)
    new_code = v.require_code(new_code, "new_code")
    with store.transaction():
        source = store.fetch("instrument_configs", code, "config")
        created = create_config(
            store,
            actor=actor,
            code=new_code,
            instrument_code=str(source["instrument_code"]),
            name=str(source["name"]),
            kind=str(source["kind"]),
            filter_name=(filter_name if filter_name is not None else source["filter_name"]),
            grating=grating if grating is not None else str(source["grating"]),
            readout_mode=(
                readout_mode if readout_mode is not None else str(source["readout_mode"])
            ),
            binning_x=binning_x if binning_x is not None else int(source["binning_x"]),
            binning_y=binning_y if binning_y is not None else int(source["binning_y"]),
            gain=gain,
            gain_milli=(
                gain_milli
                if gain is not None or gain_milli is not None
                else int(source["gain_milli"])
            ),
            default_exposure_seconds=(
                default_exposure_seconds
                if default_exposure_seconds is not None
                else source["default_exposure_seconds"]
            ),
            notes=notes if notes is not None else str(source["notes"]),
        )
        store.audit(
            actor,
            "config.new_version",
            "config",
            new_code,
            {"from": code, "version": created["version"]},
        )
        return created
