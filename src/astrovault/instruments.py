"""Instruments and detectors that mount on telescopes.

An instrument is mounted on at most one telescope. Mounting an instrument
that is already mounted elsewhere is a conflict, never a silent move:
unmounting is its own audited step so the physical history stays honest.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.errors import conflict, state
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_status import set_status
from astrovault.registry_write import coded_values, update_row
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_float
from astrovault.vocab_registry import INSTRUMENT_KINDS, INSTRUMENT_STATUSES, INSTRUMENT_TRANSITIONS

_insert = inserter("instruments", "instrument")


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
    actor, code = vt.require_actor_code(actor, code)
    scale = (
        require_float(pixel_scale_arcsec, "pixel_scale_arcsec", minimum=0.001, maximum=3600.0)
        if pixel_scale_arcsec is not None
        else None
    )
    values = coded_values(
        code,
        status="available",
        name=vt.require_text(name, "name"),
        telescope_code=None,
        kind=vt.require_choice(kind, INSTRUMENT_KINDS, "kind"),
        detector=vt.optional_text(detector, "detector", max_length=200),
        pixel_scale_arcsec=scale,
        notes=vt.optional_text(notes, "notes"),
    )
    return _insert(store, values, actor, kind=values["kind"])


def require_mounted_instrument(store: Store, telescope_code: str, instrument_code: str) -> Row:
    """The instrument, if it is currently mounted on ``telescope_code``.

    Shared by run booking, survey programs, and follow-up requests so
    the mounted check and its message exist exactly once.
    """
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["telescope_code"] != telescope_code:
        raise conflict(
            "instrument_not_mounted",
            f"instrument {instrument_code} is not mounted on {telescope_code} "
            f"(mounted on: {instrument['telescope_code'] or 'nothing'})",
        )
    return instrument


def require_instrument_kind(
    store: Store,
    instrument_code: str,
    kinds: tuple[str, ...],
    *,
    refusal_code: str,
    kind_words: str,
    takes: str,
) -> Row:
    """Fetch an instrument of an allowed kind, refusing retired ones.

    Subsystems state their kinds and words (spectrograph,
    imager-or-photometer) and share the rule and the
    ``instrument_retired`` code; ``takes`` completes the refusal
    sentence ("it takes no radial velocities").
    """
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["kind"] not in kinds:
        raise state(
            refusal_code,
            f"instrument {instrument_code} is a {instrument['kind']}, "
            f"not {kind_words}; it takes no {takes}",
        )
    if instrument["status"] == "retired":
        raise state(
            "instrument_retired",
            f"instrument {instrument_code} is retired; it takes no {takes}",
        )
    return instrument


get_instrument, list_instruments = read_shapes(
    "instruments",
    "instrument",
    INSTRUMENT_STATUSES,
    ("code", "name", "detector"),
    equality_column="telescope_code",
)


def mount_instrument(store: Store, *, actor: str, code: str, telescope_code: str) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    telescope_code = vt.require_code(telescope_code, "telescope_code")
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        telescope = store.fetch("telescopes", telescope_code, "telescope")
        if instrument["status"] == "mounted":
            raise conflict(
                "instrument_already_mounted",
                f"instrument {code} is already mounted on {instrument['telescope_code']}; "
                "unmount it first",
            )
        if instrument["status"] != "available":
            raise state(
                "instrument_not_available",
                f"instrument {code} is {instrument['status']} and cannot be mounted",
            )
        if telescope["status"] == "decommissioned":
            raise conflict(
                "telescope_decommissioned", f"telescope {telescope_code} is decommissioned"
            )
        update_row(store, "instruments", code, telescope_code=telescope_code, status="mounted")
        store.audit_action(actor, "instrument.mount", code, telescope=telescope_code)
        return store.fetch("instruments", code, "instrument")


def unmount_instrument(store: Store, *, actor: str, code: str) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        instrument = store.fetch("instruments", code, "instrument")
        if instrument["status"] != "mounted":
            raise state(
                "instrument_not_mounted",
                f"instrument {code} is not mounted (status {instrument['status']})",
            )
        previous = instrument["telescope_code"]
        update_row(store, "instruments", code, telescope_code=None, status="available")
        store.audit_action(actor, "instrument.unmount", code, telescope=previous)
        return store.fetch("instruments", code, "instrument")


def _guard_instrument_not_mounted(store: Store, instrument: Row, status: str) -> None:
    del store, status
    if instrument["status"] == "mounted":
        raise conflict(
            "instrument_mounted",
            f"instrument {instrument['code']} is mounted; unmount before maintenance changes",
        )


def _set_status(store: Store, *, actor: str, code: str, status: str, audit_action: str) -> Row:
    return set_status(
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
        raise state(
            "instrument_mount_is_explicit",
            "mount an instrument with the mount command, not a status change",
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
