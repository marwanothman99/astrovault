"""Instruments and detectors that mount on telescopes.

An instrument is mounted on at most one telescope. Mounting an instrument
that is already mounted elsewhere is a conflict, never a silent move:
unmounting is its own audited step so the physical history stays honest.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    INSTRUMENT_KINDS,
    INSTRUMENT_STATUSES,
    INSTRUMENT_TRANSITIONS,
)
from astrovault.errors import ConflictError, StateError
from astrovault.store import Row, Store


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
    actor, code = v.require_actor_code(actor, code)
    scale = (
        v.require_float(pixel_scale_arcsec, "pixel_scale_arcsec", minimum=0.001, maximum=3600.0)
        if pixel_scale_arcsec is not None
        else None
    )
    values: dict[str, object] = {
        "code": code,
        "telescope_code": None,
        "name": v.require_text(name, "name"),
        "kind": v.require_choice(kind, INSTRUMENT_KINDS, "kind"),
        "detector": v.optional_text(detector, "detector", max_length=200),
        "pixel_scale_arcsec": scale,
        "status": "available",
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "instruments", code, "instrument")
        rc.insert_row(store, "instruments", values)
        store.audit(actor, "instrument.create", "instrument", code, {"kind": values["kind"]})
        return store.fetch("instruments", code, "instrument")


def get_instrument(store: Store, code: str) -> Row:
    return store.fetch("instruments", v.require_code(code), "instrument")


def list_instruments(
    store: Store, *, telescope_code: str | None = None, page: rc.Page | None = None
) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "instruments",
        statuses=INSTRUMENT_STATUSES,
        search_columns=("code", "name", "detector"),
        page=page,
        equality=("telescope_code", telescope_code),
    )


def mount_instrument(store: Store, *, actor: str, code: str, telescope_code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    telescope_code = v.require_code(telescope_code, "telescope_code")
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
        rc.update_row(
            store,
            "instruments",
            code,
            {"telescope_code": telescope_code, "status": "mounted"},
        )
        store.audit(actor, "instrument.mount", "instrument", code, {"telescope": telescope_code})
        return store.fetch("instruments", code, "instrument")


def unmount_instrument(store: Store, *, actor: str, code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        if instrument["status"] != "mounted":
            raise StateError(
                f"instrument {code} is not mounted (status {instrument['status']})",
                code="instrument_not_mounted",
            )
        previous = instrument["telescope_code"]
        rc.update_row(
            store,
            "instruments",
            code,
            {"telescope_code": None, "status": "available"},
        )
        store.audit(actor, "instrument.unmount", "instrument", code, {"telescope": previous})
        return store.fetch("instruments", code, "instrument")


def _guard_instrument_not_mounted(store: Store, instrument: Row, status: str) -> None:
    del store, status
    if instrument["status"] == "mounted":
        raise ConflictError(
            f"instrument {instrument['code']} is mounted; unmount before maintenance changes",
            code="instrument_mounted",
        )


def _set_status(store: Store, *, actor: str, code: str, status: str, audit_action: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="instruments",
        label="instrument",
        code=code,
        status=status,
        statuses=INSTRUMENT_STATUSES,
        transitions=INSTRUMENT_TRANSITIONS,
        audit_action=audit_action,
        guard=_guard_instrument_not_mounted,
    )


def set_instrument_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move an instrument through its declared lifecycle (mounted excluded).

    Mounting and unmounting have their own commands because they also set
    the telescope; this setter covers available/maintenance/retired and
    refuses to strand a mounted instrument.
    """
    if status == "mounted":
        raise StateError(
            "mount an instrument with the mount command, not a status change",
            code="instrument_mount_is_explicit",
        )
    return _set_status(
        store, actor=actor, code=code, status=status, audit_action="instrument.status"
    )


def set_instrument_maintenance(store: Store, *, actor: str, code: str, in_maintenance: bool) -> Row:
    """Toggle maintenance through the declared instrument transitions."""
    return _set_status(
        store,
        actor=actor,
        code=code,
        status="maintenance" if in_maintenance else "available",
        audit_action="instrument.maintenance",
    )
