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

from dataclasses import dataclass

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import CONFIG_KINDS, CONFIG_STATUSES, EXPOSURE_FILTERS, READOUT_MODES
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.registry_shapes import getter, insert_audited, lister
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


@dataclass(frozen=True)
class ConfigChanges:
    """Optional configuration fields; ``None`` means leave unchanged.

    One declared shape shared by draft updates and new-version clones,
    so the two paths validate identically. An empty filter or grating
    clears it; giving neither gain spelling leaves the gain alone.
    """

    filter_name: str | None = None
    grating: str | None = None
    readout_mode: str | None = None
    binning_x: int | None = None
    binning_y: int | None = None
    gain: str | int | None = None
    gain_milli: int | None = None
    default_exposure_seconds: int | None = None
    notes: str | None = None


def _resolve(changes: ConfigChanges, base: Row | None) -> dict[str, object]:
    """Validate given fields; fall back to ``base`` values when cloning."""
    values: dict[str, object] = {}

    def take(field: str, raw: object, validate: object) -> None:
        if raw is not None:
            values[field] = validate(raw)  # type: ignore[operator]
        elif base is not None:
            values[field] = base[field]

    take(
        "filter_name",
        changes.filter_name,
        lambda raw: None if raw == "" else v.require_choice(str(raw), EXPOSURE_FILTERS, "filter"),
    )
    take(
        "grating", changes.grating, lambda raw: v.optional_text(str(raw), "grating", max_length=100)
    )
    take(
        "readout_mode",
        changes.readout_mode,
        lambda raw: v.require_choice(str(raw), READOUT_MODES, "readout_mode"),
    )
    for field in ("binning_x", "binning_y"):
        take(
            field,
            getattr(changes, field),
            lambda raw, f=field: v.require_int(raw, f, minimum=1, maximum=8),
        )
    take(
        "default_exposure_seconds",
        changes.default_exposure_seconds,
        lambda raw: v.require_int(raw, "default_exposure_seconds", minimum=1, maximum=86_400),
    )
    take("notes", changes.notes, lambda raw: v.optional_text(str(raw), "notes"))
    if changes.gain is not None or changes.gain_milli is not None:
        values["gain_milli"] = _gain(changes.gain, changes.gain_milli)
    elif base is not None and "gain_milli" in base:
        values["gain_milli"] = base["gain_milli"]
    return values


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
        "status": "draft",
        **_resolve(
            ConfigChanges(
                filter_name=filter_name,
                grating=grating,
                readout_mode=readout_mode,
                binning_x=binning_x,
                binning_y=binning_y,
                gain=gain,
                gain_milli=gain_milli,
                default_exposure_seconds=default_exposure_seconds,
                notes=notes,
            ),
            {"filter_name": None, "default_exposure_seconds": None},
        ),
    }
    explicit = v.optional_int(version, "version", minimum=1, maximum=MAX_VERSION)
    with store.transaction():
        return _insert_config(store, actor=actor, values=values, explicit_version=explicit)


def _insert_config(
    store: Store, *, actor: str, values: dict[str, object], explicit_version: int | None = None
) -> Row:
    """Insert one draft config inside the caller's transaction.

    Shared by creation and new-version clones: the instrument must not
    be retired, and the version is the next for instrument+name unless
    an explicit, strictly greater one was given.
    """
    code = str(values["code"])
    instrument_code = str(values["instrument_code"])
    rc.ensure_absent(store, "instrument_configs", code, "config")
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["status"] == "retired":
        raise StateError(
            f"instrument {instrument_code} is retired; it takes no new configs",
            code="instrument_retired",
        )
    next_version = _next_version(store, instrument_code, str(values["name"]))
    if explicit_version is not None and explicit_version < next_version:
        raise ConflictError(
            f"version {explicit_version} does not exceed existing versions of "
            f"{values['name']!r} on {instrument_code} (next is {next_version})",
            code="config_version_not_increasing",
        )
    values["version"] = explicit_version if explicit_version is not None else next_version
    return insert_audited(
        store,
        "instrument_configs",
        "config",
        values,
        actor=actor,
        detail={
            "instrument": instrument_code,
            "kind": values["kind"],
            "name": values["name"],
            "version": values["version"],
        },
        enrich=enrich_config,
    )


get_config = getter("instrument_configs", "config", enrich_config)

list_configs = lister(
    "instrument_configs",
    CONFIG_STATUSES,
    ("code", "name", "grating"),
    filters=(("instrument_code", None), ("kind", CONFIG_KINDS)),
    enrich=enrich_config,
)


def update_config(store: Store, *, actor: str, code: str, changes: ConfigChanges) -> Row:
    """Edit a draft configuration; active/retired rows are immutable."""
    actor, code = v.require_actor_code(actor, code)
    values = _resolve(changes, None)
    if not values:
        raise ValidationError("nothing to update", code="no_changes")
    with store.transaction():
        config = store.fetch("instrument_configs", code, "config")
        if config["status"] != "draft":
            raise StateError(
                f"config {code} is {config['status']}; only drafts can be edited, "
                "create a new version instead",
                code="config_not_draft",
            )
        rc.update_row(store, "instrument_configs", code, values)
        store.audit(actor, "config.update", "config", code, {"fields": sorted(values)})
        return enrich_config(store.fetch("instrument_configs", code, "config"))


def new_config_version(
    store: Store, *, actor: str, code: str, new_code: str, changes: ConfigChanges | None = None
) -> Row:
    """Clone a configuration as the next draft version of its name."""
    actor, code = v.require_actor_code(actor, code)
    new_code = v.require_code(new_code, "new_code")
    with store.transaction():
        source = store.fetch("instrument_configs", code, "config")
        values: dict[str, object] = {
            "code": new_code,
            "instrument_code": source["instrument_code"],
            "name": source["name"],
            "kind": source["kind"],
            "status": "draft",
            **_resolve(changes or ConfigChanges(), source),
        }
        created = _insert_config(store, actor=actor, values=values)
        store.audit(
            actor,
            "config.new_version",
            "config",
            new_code,
            {"from": code, "version": created["version"]},
        )
        return created
