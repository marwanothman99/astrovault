"""Exposures: individual integrations taken during an observing run.

Rules, all re-read inside the write transaction:

- The exposure window lies strictly inside the run window:
  ``run.starts_at <= started_at`` and ``started_at + duration <=
  run.ends_at``. There is no tolerance; an exposure that would end after
  the run ends is refused, not clipped.
- The target must be on the run's target plan. Unplanned pointings are
  refused (``target_not_planned``) so the night plan stays the record of
  what was intended.
- If the run booked an instrument, the exposure uses that instrument.
- An optional instrument configuration must belong to the exposure's
  instrument and be active; omitted duration, filter, and readout then
  fall back to the configuration's defaults (explicit values win).
- Non-failed exposures on one instrument may not overlap in time.
- ``planned -> captured/failed`` only once the run is in progress or
  completed; a scheduled run has taken nothing yet.

Duration is integer seconds; seeing and airmass are integer thousandths
(milli-arcseconds, milli-airmass) parsed exactly from decimal text.
"""

from __future__ import annotations

import datetime as dt

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_registry as vr
from astrovault.config_activation import require_usable_config
from astrovault.errors import conflict, missing, refuse, state
from astrovault.registry_shapes import child_lister
from astrovault.registry_status import check_transition
from astrovault.registry_write import fetch_by_id, insert_row, now_text
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime

MAX_DURATION_SECONDS = 24 * 60 * 60
MAX_SEEING_MILLI_ARCSEC = 60_000
MIN_AIRMASS_MILLI = 1000
MAX_AIRMASS_MILLI = 10_000


def require_exposure_match(
    store: Store, exposure_id: int, target_code: str, instrument_code: str, *, joiner: str = "on"
) -> Row:
    """The named exposure, if it is this target on this instrument.

    Measurements that cite an exposure (photometry points, radial
    velocities) share the mismatch refusal; ``joiner`` keeps each
    subsystem's sentence ("not X on Y" / "not X with Y").
    """
    exposure = fetch_by_id(store, "exposures", exposure_id, "exposure")
    if exposure["target_code"] != target_code or exposure["instrument_code"] != instrument_code:
        raise state(
            "exposure_mismatch",
            f"exposure {exposure_id} is {exposure['target_code']} {joiner} "
            f"{exposure['instrument_code']}, not {target_code} {joiner} {instrument_code}",
        )
    return exposure


def enrich_exposure(row: Row) -> Row:
    started = parse_datetime(str(row["started_at"]), "started_at")
    row["ends_at"] = format_datetime(started + dt.timedelta(seconds=int(row["duration_seconds"])))
    seeing = row["seeing_milli_arcsec"]
    row["seeing_arcsec"] = vn.format_milli(int(seeing)) if seeing is not None else None
    airmass = row["airmass_milli"]
    row["airmass"] = vn.format_milli(int(airmass)) if airmass is not None else None
    return row


def _seeing(value: str | int | None) -> int | None:
    if value is None:
        return None
    milli = vn.parse_decimal_milli(value, "seeing_arcsec")
    if not 1 <= milli <= MAX_SEEING_MILLI_ARCSEC:
        raise refuse("out_of_range", f"seeing_arcsec must be above 0 and at most 60: {value!r}")
    return milli


def _airmass(value: str | int | None) -> int | None:
    if value is None:
        return None
    milli = vn.parse_decimal_milli(value, "airmass")
    if not MIN_AIRMASS_MILLI <= milli <= MAX_AIRMASS_MILLI:
        raise refuse("out_of_range", f"airmass must be between 1 and 10: {value!r}")
    return milli


def resolve_exposure_run(
    store: Store, exposure_id: int | None, run_code: str | None, *, mismatch_code: str
) -> tuple[Row | None, str | None]:
    """Validate an exposure/run reference pair and derive the run.

    Shared by product provenance and pipeline job inputs: the exposure
    must exist, a given run must be the exposure's run (refused with
    the caller's mismatch code), and an omitted run derives from the
    exposure. Returns the exposure row (or None) and the run code.
    """
    if exposure_id is None:
        return None, run_code
    exposure = store.query_one("SELECT * FROM exposures WHERE id = ?", (exposure_id,))
    if exposure is None:
        raise missing("exposure_not_found", f"exposure not found: {exposure_id}")
    if run_code is not None and exposure["run_code"] != run_code:
        raise conflict(
            mismatch_code,
            f"exposure {exposure_id} belongs to run {exposure['run_code']}, " f"not {run_code}",
        )
    return exposure, str(exposure["run_code"])


def _apply_config_defaults(
    store: Store,
    *,
    config_code: str | None,
    instrument_code: str,
    duration_seconds: int | None,
    filter_name: str | None,
    readout_mode: str | None,
) -> tuple[int, str, str]:
    """Fill omitted exposure fields from the active config, or refuse.

    Explicit values win; a config must belong to the instrument and be
    active. Duration and filter have no other default, so omitting
    both the value and a config that supplies it is a blank field.
    """
    if config_code is not None:
        config = require_usable_config(store, config_code, instrument_code)
        if duration_seconds is None:
            duration_seconds = config["default_exposure_seconds"]
        if filter_name is None:
            filter_name = config["filter_name"]
        if readout_mode is None:
            readout_mode = str(config["readout_mode"])
    if duration_seconds is None:
        raise refuse(
            "blank_field", "duration_seconds is required (or give a config with a default)"
        )
    if filter_name is None:
        raise refuse("blank_field", "filter is required (or give a config with a filter)")
    return int(duration_seconds), str(filter_name), readout_mode or "slow"


def create_exposure(
    store: Store,
    *,
    actor: str,
    run_code: str,
    target_code: str,
    instrument_code: str,
    started_at: str,
    duration_seconds: int | None = None,
    filter_name: str | None = None,
    readout_mode: str | None = None,
    config_code: str | None = None,
    seeing_arcsec: str | int | None = None,
    airmass: str | int | None = None,
    notes: str = "",
) -> Row:
    actor, run_code, target_code, instrument_code = vt.require_actor_codes(
        actor,
        run_code=run_code,
        target_code=target_code,
        instrument_code=instrument_code,
    )
    started = parse_datetime(started_at, "started_at")
    config_code = vt.optional_code(config_code, "config_code")
    if duration_seconds is not None:
        duration_seconds = vn.require_int(
            duration_seconds, "duration_seconds", minimum=1, maximum=MAX_DURATION_SECONDS
        )
    if filter_name is not None:
        filter_name = vt.require_choice(filter_name, vr.EXPOSURE_FILTERS, "filter")
    if readout_mode is not None:
        readout_mode = vt.require_choice(readout_mode, vr.READOUT_MODES, "readout_mode")
    seeing = _seeing(seeing_arcsec)
    airmass_milli = _airmass(airmass)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        run = store.fetch("observing_runs", run_code, "run")
        if run["status"] in ("cancelled", "weather_lost", "interrupted"):
            raise state(
                "run_not_active", f"run {run_code} is {run['status']}; it takes no exposures"
            )
        store.fetch("targets", target_code, "target")
        store.fetch("instruments", instrument_code, "instrument")
        duration_seconds, filter_name, readout_mode = _apply_config_defaults(
            store,
            config_code=config_code,
            instrument_code=instrument_code,
            duration_seconds=duration_seconds,
            filter_name=filter_name,
            readout_mode=readout_mode,
        )
        ends = started + dt.timedelta(seconds=duration_seconds)
        if run["instrument_code"] is not None and run["instrument_code"] != instrument_code:
            raise conflict(
                "exposure_instrument_mismatch",
                f"run {run_code} booked instrument {run['instrument_code']}, "
                f"not {instrument_code}",
            )
        planned = store.query_one(
            "SELECT target_code FROM run_targets WHERE run_code = ? AND target_code = ?",
            (run_code, target_code),
        )
        if planned is None:
            raise conflict(
                "target_not_planned", f"target {target_code} is not on run {run_code}'s target plan"
            )
        run_start = parse_datetime(str(run["starts_at"]), "starts_at")
        run_end = parse_datetime(str(run["ends_at"]), "ends_at")
        if started < run_start or ends > run_end:
            raise conflict(
                "exposure_outside_run_window",
                f"exposure {format_datetime(started)}..{format_datetime(ends)} "
                f"lies outside run {run_code} window "
                f"{run['starts_at']}..{run['ends_at']}",
            )
        clash = store.query_one(
            "SELECT id FROM exposures WHERE instrument_code = ? AND status != 'failed' "
            "AND started_at < ? "
            "AND CAST(strftime('%s', started_at) AS INTEGER) + duration_seconds "
            "> CAST(strftime('%s', ?) AS INTEGER) ORDER BY started_at LIMIT 1",
            (instrument_code, format_datetime(ends), format_datetime(started)),
        )
        if clash is not None:
            raise conflict(
                "exposure_overlap",
                f"instrument {instrument_code} already has exposure {clash['id']} "
                "overlapping this window",
            )
        exposure_id = insert_row(
            store,
            "exposures",
            {
                "run_code": run_code,
                "target_code": target_code,
                "instrument_code": instrument_code,
                "started_at": format_datetime(started),
                "duration_seconds": duration_seconds,
                "filter_name": filter_name,
                "readout_mode": readout_mode,
                "status": "planned",
                "seeing_milli_arcsec": seeing,
                "airmass_milli": airmass_milli,
                "notes": notes,
                "config_code": config_code,
            },
        )
        store.audit_action(
            actor,
            "exposure.create",
            str(exposure_id),
            run=run_code,
            target=target_code,
            filter=filter_name,
            config=config_code,
        )
        return enrich_exposure(fetch_by_id(store, "exposures", exposure_id, "exposure"))


def get_exposure(store: Store, exposure_id: int) -> Row:
    exposure_id = vn.require_id(exposure_id, "exposure_id")
    return enrich_exposure(fetch_by_id(store, "exposures", exposure_id, "exposure"))


list_exposures = child_lister(
    "exposures",
    "started_at, id",
    (
        ("run_code", None),
        ("target_code", None),
        ("instrument_code", None),
        ("status", vr.EXPOSURE_STATUSES),
        ("config_code", None),
    ),
    enrich=enrich_exposure,
)


def _decide_exposure(
    store: Store,
    *,
    actor: str,
    exposure_id: int,
    status: str,
    seeing_arcsec: str | int | None,
    airmass: str | int | None,
    notes: str,
) -> Row:
    actor, exposure_id = vn.require_actor_id(actor, exposure_id, "exposure_id")
    seeing = _seeing(seeing_arcsec)
    airmass_milli = _airmass(airmass)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        exposure = fetch_by_id(store, "exposures", exposure_id, "exposure")
        check_transition(str(exposure["status"]), status, vr.EXPOSURE_TRANSITIONS, "exposure")
        run = store.fetch("observing_runs", str(exposure["run_code"]), "run")
        if run["status"] not in ("in_progress", "completed"):
            raise state(
                "run_not_in_progress",
                f"run {run['code']} is {run['status']}; exposures are marked "
                "captured/failed only while it is in progress or completed",
            )
        store.conn.execute(
            "UPDATE exposures SET status = ?, "
            "seeing_milli_arcsec = COALESCE(?, seeing_milli_arcsec), "
            "airmass_milli = COALESCE(?, airmass_milli), "
            "notes = CASE WHEN ? != '' THEN ? ELSE notes END, updated_at = ? WHERE id = ?",
            (status, seeing, airmass_milli, notes, notes, now_text(), exposure_id),
        )
        store.audit_action(
            actor,
            f"exposure.{status}",
            str(exposure_id),
            **{"from": exposure["status"]},
            run=run["code"],
        )
        return enrich_exposure(fetch_by_id(store, "exposures", exposure_id, "exposure"))


def capture_exposure(
    store: Store,
    *,
    actor: str,
    exposure_id: int,
    seeing_arcsec: str | int | None = None,
    airmass: str | int | None = None,
    notes: str = "",
) -> Row:
    return _decide_exposure(
        store,
        actor=actor,
        exposure_id=exposure_id,
        status="captured",
        seeing_arcsec=seeing_arcsec,
        airmass=airmass,
        notes=notes,
    )


def fail_exposure(store: Store, *, actor: str, exposure_id: int, reason: str = "") -> Row:
    return _decide_exposure(
        store,
        actor=actor,
        exposure_id=exposure_id,
        status="failed",
        seeing_arcsec=None,
        airmass=None,
        notes=reason,
    )
