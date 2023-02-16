"""Instruments and detectors that mount on telescopes.

An instrument is mounted on at most one telescope. Mounting an instrument
that is already mounted elsewhere is a conflict, never a silent move:
unmounting is its own audited step so the physical history stays honest.
"""

from __future__ import annotations

from astrovault.declarations import INSTRUMENT_KINDS, INSTRUMENT_STATUSES
from astrovault.errors import ConflictError, StateError
from astrovault.registry_common import ensure_absent, list_rows, now_text
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_text,
)


def create_instrument(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    kind: str,
    detector: str = "",
    pixel_scale_arcsec: float | None = None,
    notes: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    scale = (
        require_float(pixel_scale_arcsec, "pixel_scale_arcsec", minimum=0.001, maximum=3600.0)
        if pixel_scale_arcsec is not None
        else None
    )
    values = (
        code,
        require_text(name, "name"),
        require_choice(kind, INSTRUMENT_KINDS, "kind"),
        optional_text(detector, "detector", max_length=200),
        scale,
        optional_text(notes, "notes"),
    )
    with store.transaction():
        ensure_absent(store, "instruments", code, "instrument")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO instruments(code, telescope_code, name, kind, detector, "
            "pixel_scale_arcsec, status, notes, created_at, updated_at) "
            "VALUES (?, NULL, ?, ?, ?, ?, 'available', ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "instrument.create", "instrument", code, {"kind": values[2]})
        return store.fetch("instruments", code, "instrument")


def get_instrument(store: Store, code: str) -> Row:
    return store.fetch("instruments", require_code(code), "instrument")


def list_instruments(
    store: Store,
    *,
    status: str | None = None,
    telescope_code: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, INSTRUMENT_STATUSES, "status")
    return list_rows(
        store, "instruments", status=status, search=search,
        search_columns=("code", "name", "detector"), limit=limit, offset=offset,
        extra_where="AND (:extra0 IS NULL OR telescope_code = :extra0)",
        extra_params=(telescope_code,),
    )


def mount_instrument(
    store: Store, *, actor: str, code: str, telescope_code: str
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    telescope_code = require_code(telescope_code, "telescope_code")
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        telescope = store.fetch("telescopes", telescope_code, "telescope")
        if instrument["status"] == "mounted":
            raise ConflictError(
                f"instrument {code} is already mounted on {instrument['telescope_code']}; "
                "unmount it first",
                code="instrument_already_mounted",
            )
        if instrument["status"] != "available":
            raise StateError(
                f"instrument {code} is {instrument['status']} and cannot be mounted",
                code="instrument_not_available",
            )
        if telescope["status"] == "decommissioned":
            raise ConflictError(
                f"telescope {telescope_code} is decommissioned", code="telescope_decommissioned"
            )
        store.conn.execute(
            "UPDATE instruments SET telescope_code = ?, status = 'mounted', "
            "updated_at = ? WHERE code = ?",
            (telescope_code, now_text(), code),
        )
        store.audit(actor, "instrument.mount", "instrument", code,
                    {"telescope": telescope_code})
        return store.fetch("instruments", code, "instrument")


def unmount_instrument(store: Store, *, actor: str, code: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        if instrument["status"] != "mounted":
            raise StateError(
                f"instrument {code} is not mounted (status {instrument['status']})",
                code="instrument_not_mounted",
            )
        previous = instrument["telescope_code"]
        store.conn.execute(
            "UPDATE instruments SET telescope_code = NULL, status = 'available', "
            "updated_at = ? WHERE code = ?",
            (now_text(), code),
        )
        store.audit(actor, "instrument.unmount", "instrument", code,
                    {"telescope": previous})
        return store.fetch("instruments", code, "instrument")


def set_instrument_maintenance(
    store: Store, *, actor: str, code: str, in_maintenance: bool
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    target = "maintenance" if in_maintenance else "available"
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        if instrument["status"] == "mounted":
            raise ConflictError(
                f"instrument {code} is mounted; unmount before maintenance changes",
                code="instrument_mounted",
            )
        if instrument["status"] == "retired":
            raise StateError(f"instrument {code} is retired", code="instrument_retired")
        if instrument["status"] == target:
            raise StateError(f"instrument {code} is already {target}",
                             code="already_in_state")
        store.conn.execute(
            "UPDATE instruments SET status = ?, updated_at = ? WHERE code = ?",
            (target, now_text(), code),
        )
        store.audit(actor, "instrument.maintenance", "instrument", code, {"to": target})
        return store.fetch("instruments", code, "instrument")
