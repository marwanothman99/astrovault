"""Arc calibration lamps: lifetime accounting on a spectrograph.

A lamp belongs to one spectrograph for its whole life: moving a
lamp between instruments is a new lamp record, because the usage
history and the line intensities a fit relied on belong to the
pairing, not to the glass alone. The rated lifetime is whole
hours as the manufacturer states it; usage accumulates in exact
minutes from the manual usage log, optionally tied to the
exposure that burned the arc. Astrovault does not infer usage from
exposure durations — an arc exposure's shutter time is not the
lamp's strike time, and guessing would corrupt the very
accounting that decides when to order a replacement.

Usage may exceed the rated lifetime: lamps do not stop emitting
at their rating, they fade, so the record reports
``over_lifetime`` and a negative remaining figure rather than
refusing the log entry that proves the lamp still works.
``near_lifetime`` flags a lamp at or past ninety percent of its
rating while it is still in service, which is the ordering
signal metrics surfaces. Only an installed lamp takes usage; a
spare on the shelf accrues nothing, and a failed or retired
lamp's account is closed to new minutes.

The lamp type and instrument are identity and never change by
update. Lifetime rating and installation date are correctable
(a misread datasheet, a transposed date) except once retired,
when only notes may still be amended — the closed account of a
disposed lamp should not quietly acquire a longer rating.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.spectroscopy_common import require_spectrograph
from astrovault.store import Row, Store
from astrovault.validation_dates import optional_date

MAX_USED_MINUTES = 100_000_000


def enrich_lamp(row: Row) -> Row:
    """Lifetime arithmetic beside the stored rating and usage."""
    lifetime_minutes = int(row["lifetime_hours"]) * 60
    used = int(row["used_minutes"])
    row["lifetime_minutes"] = lifetime_minutes
    row["remaining_minutes"] = lifetime_minutes - used
    row["used_bps"] = vn.share_bps(used, lifetime_minutes)
    row["near_lifetime"] = (
        row["status"] != "retired" and row["used_bps"] >= vs.LAMP_NEAR_LIFETIME_BPS
    )
    row["over_lifetime"] = used > lifetime_minutes
    return row


_insert = inserter("arc_lamps", "lamp", enrich=enrich_lamp)


def create_lamp(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    lamp_type: str,
    lifetime_hours: int,
    status: str = "spare",
    installed_on: str | None = None,
    used_minutes: int = 0,
    notes: str = "",
) -> Row:
    """Register a lamp on a spectrograph, audited.

    The instrument must be a spectrograph and not retired. A lamp
    adopted mid-life may state the minutes it has already burned;
    that opening balance is part of the audit detail, so a later
    reader can tell measured usage from adopted usage.
    """
    actor, code = vt.require_actor_code(actor, code)
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    values = rc.coded_values(
        code,
        status=vt.require_choice(status, vs.LAMP_STATUSES, "status"),
        instrument_code=instrument_code,
        lamp_type=vt.require_choice(lamp_type, vs.LAMP_TYPES, "lamp_type"),
        installed_on=optional_date(installed_on, "installed_on"),
        lifetime_hours=vn.require_int(
            lifetime_hours,
            "lifetime_hours",
            minimum=vs.MIN_LIFETIME_HOURS,
            maximum=vs.MAX_LIFETIME_HOURS,
        ),
        used_minutes=vn.require_int(
            used_minutes, "used_minutes", minimum=0, maximum=MAX_USED_MINUTES
        ),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        require_spectrograph(store, instrument_code, "arc lamps")
        return _insert(
            store,
            values,
            actor,
            instrument=instrument_code,
            lamp_type=values["lamp_type"],
            lifetime_hours=values["lifetime_hours"],
            opening_used_minutes=values["used_minutes"],
        )


def _install_guard(store: Store, row: Row, status: str) -> None:
    """Installing a lamp needs a live spectrograph to install it in."""
    if status == "installed":
        require_spectrograph(store, str(row["instrument_code"]), "arc lamps")


_get_lamp, _list_lamps, _set_lamp_status = entity_shapes(
    "arc_lamps",
    "lamp",
    vs.LAMP_STATUSES,
    vs.LAMP_TRANSITIONS,
    ("code", "notes"),
    enrich=enrich_lamp,
    guard=_install_guard,
    filters=(("instrument_code", None), ("lamp_type", vs.LAMP_TYPES)),
    parent=("instrument_code", "instruments", "instrument"),
)


def get_lamp(store: Store, code: str) -> Row:
    """One lamp with its lifetime arithmetic."""
    return _get_lamp(store, code)


def list_lamps(
    store: Store, page: rc.Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged lamps, filterable by instrument and lamp type.

    A named instrument must exist, so a mistyped filter is
    not-found rather than an empty shelf that looks like no lamps.
    """
    return _list_lamps(store, page, **filters)


def set_lamp_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a lamp through its lifecycle, audited.

    Installing re-checks the spectrograph inside the transaction:
    a spare whose instrument retired while it sat on the shelf
    cannot be installed into a dead spectrograph.
    """
    return _set_lamp_status(store, actor=actor, code=code, status=status)


def update_lamp(
    store: Store,
    *,
    actor: str,
    code: str,
    lifetime_hours: int | None = None,
    installed_on: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct rating, installation date, or notes; identity is fixed.

    An empty ``installed_on`` clears the date (unknown is honest);
    a retired lamp accepts notes only.
    """
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if lifetime_hours is not None:
        changes["lifetime_hours"] = vn.require_int(
            lifetime_hours,
            "lifetime_hours",
            minimum=vs.MIN_LIFETIME_HOURS,
            maximum=vs.MAX_LIFETIME_HOURS,
        )
    if installed_on is not None:
        changes["installed_on"] = optional_date(installed_on, "installed_on")
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        lamp = store.fetch("arc_lamps", code, "lamp")
        if lamp["status"] == "retired" and set(changes) - {"notes"}:
            raise state(
                "lamp_retired",
                f"lamp {code} is retired; only its notes may still change",
            )
        row = rc.apply_update(
            store,
            actor,
            code,
            changes,
            "lamp.update",
            {"fields": sorted(changes)},
            table="arc_lamps",
            label="lamp",
        )
        return enrich_lamp(row)


def record_lamp_usage(
    store: Store,
    *,
    actor: str,
    code: str,
    used_at: str,
    minutes: int,
    exposure_id: int | None = None,
    notes: str = "",
) -> Row:
    """Log arc minutes against an installed lamp, audited.

    The log row and the lamp's accumulated minutes move in one
    transaction, so the total can never disagree with the log.
    One entry per lamp per instant: a second entry at the same
    instant is a double-logged strike, refused as a conflict.
    A linked exposure must belong to the lamp's instrument.
    Returns the log row with the lamp's new totals beside it.
    """
    actor, code = vt.require_actor_code(actor, code)
    minutes = vn.require_int(minutes, "minutes", minimum=1, maximum=vs.MAX_USAGE_MINUTES)
    exposure_id = vn.optional_id(exposure_id, "exposure_id")
    instant = parse_at(used_at, "used_at")
    values: dict[str, object] = {
        "lamp_code": code,
        "used_at": instant,
        "minutes": minutes,
        "exposure_id": exposure_id,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        lamp = store.fetch("arc_lamps", code, "lamp")
        if lamp["status"] != "installed":
            raise state(
                "lamp_not_installed",
                f"lamp {code} is {lamp['status']}; only an installed lamp takes usage",
            )
        if exposure_id is not None:
            exposure = fetch_by_id(store, "exposures", exposure_id, "exposure")
            if exposure["instrument_code"] != lamp["instrument_code"]:
                raise state(
                    "exposure_mismatch",
                    f"exposure {exposure_id} used {exposure['instrument_code']}, "
                    f"not the lamp's instrument {lamp['instrument_code']}",
                )
        duplicate = store.query_one(
            "SELECT id FROM lamp_usage_log WHERE lamp_code = ? AND used_at = ?",
            (code, instant),
        )
        if duplicate is not None:
            raise conflict(
                "lamp_usage_exists",
                f"lamp {code} already has usage logged at {instant} (id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "lamp_usage_log",
            values,
            actor,
            "lamp.usage",
            lamp=code,
            minutes=minutes,
            used_at=instant,
        )
        rc.update_row(
            store, "arc_lamps", code, {"used_minutes": int(lamp["used_minutes"]) + minutes}
        )
        fresh = enrich_lamp(store.fetch("arc_lamps", code, "lamp"))
        row["lamp_used_minutes"] = fresh["used_minutes"]
        row["lamp_remaining_minutes"] = fresh["remaining_minutes"]
        row["lamp_near_lifetime"] = fresh["near_lifetime"]
        row["lamp_over_lifetime"] = fresh["over_lifetime"]
        return row


def list_lamp_usage(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """Paged usage log for one lamp, oldest first; the lamp must exist."""
    code = vt.require_code(code)
    store.fetch("arc_lamps", code, "lamp")
    return rc.paged_table(
        store,
        "lamp_usage_log",
        equals={"lamp_code": code},
        order_by="used_at, id",
        page=(limit, offset),
    )
