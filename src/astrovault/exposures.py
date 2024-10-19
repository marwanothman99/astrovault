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

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.config_activation import require_usable_config
from astrovault.declarations import (
    EXPOSURE_FILTERS,
    EXPOSURE_STATUSES,
    EXPOSURE_TRANSITIONS,
    READOUT_MODES,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Row, Store

MAX_DURATION_SECONDS = 24 * 60 * 60
MAX_SEEING_MILLI_ARCSEC = 60_000
MIN_AIRMASS_MILLI = 1000
MAX_AIRMASS_MILLI = 10_000


def enrich_exposure(row: Row) -> Row:
    started = v.parse_datetime(str(row["started_at"]), "started_at")
    row["ends_at"] = v.format_datetime(started + dt.timedelta(seconds=int(row["duration_seconds"])))
    seeing = row["seeing_milli_arcsec"]
    row["seeing_arcsec"] = v.format_milli(int(seeing)) if seeing is not None else None
    airmass = row["airmass_milli"]
    row["airmass"] = v.format_milli(int(airmass)) if airmass is not None else None
    return row


def _seeing(value: str | int | None) -> int | None:
    if value is None:
        return None
    milli = v.parse_decimal_milli(value, "seeing_arcsec")
    if not 1 <= milli <= MAX_SEEING_MILLI_ARCSEC:
        raise ValidationError(
            f"seeing_arcsec must be above 0 and at most 60: {value!r}", code="out_of_range"
        )
    return milli


def _airmass(value: str | int | None) -> int | None:
    if value is None:
        return None
    milli = v.parse_decimal_milli(value, "airmass")
    if not MIN_AIRMASS_MILLI <= milli <= MAX_AIRMASS_MILLI:
        raise ValidationError(f"airmass must be between 1 and 10: {value!r}", code="out_of_range")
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
        raise NotFoundError(f"exposure not found: {exposure_id}", code="exposure_not_found")
    if run_code is not None and exposure["run_code"] != run_code:
        raise ConflictError(
            f"exposure {exposure_id} belongs to run {exposure['run_code']}, " f"not {run_code}",
            code=mismatch_code,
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
        raise ValidationError(
            "duration_seconds is required (or give a config with a default)", code="blank_field"
        )
    if filter_name is None:
        raise ValidationError(
            "filter is required (or give a config with a filter)", code="blank_field"
        )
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
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    target_code = v.require_code(target_code, "target_code")
    instrument_code = v.require_code(instrument_code, "instrument_code")
    started = v.parse_datetime(started_at, "started_at")
    config_code = v.optional_code(config_code, "config_code")
    if duration_seconds is not None:
        duration_seconds = v.require_int(
            duration_seconds, "duration_seconds", minimum=1, maximum=MAX_DURATION_SECONDS
        )
    if filter_name is not None:
        filter_name = v.require_choice(filter_name, EXPOSURE_FILTERS, "filter")
    if readout_mode is not None:
        readout_mode = v.require_choice(readout_mode, READOUT_MODES, "readout_mode")
    seeing = _seeing(seeing_arcsec)
    airmass_milli = _airmass(airmass)
    notes = v.optional_text(notes, "notes")
    with store.transaction():
        run = store.fetch("observing_runs", run_code, "run")
        if run["status"] in ("cancelled", "weather_lost"):
            raise StateError(
                f"run {run_code} is {run['status']}; it takes no exposures", code="run_not_active"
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
            raise ConflictError(
                f"run {run_code} booked instrument {run['instrument_code']}, "
                f"not {instrument_code}",
                code="exposure_instrument_mismatch",
            )
        planned = store.query_one(
            "SELECT target_code FROM run_targets WHERE run_code = ? AND target_code = ?",
            (run_code, target_code),
        )
        if planned is None:
            raise ConflictError(
                f"target {target_code} is not on run {run_code}'s target plan",
                code="target_not_planned",
            )
        run_start = v.parse_datetime(str(run["starts_at"]), "starts_at")
        run_end = v.parse_datetime(str(run["ends_at"]), "ends_at")
        if started < run_start or ends > run_end:
            raise ConflictError(
                f"exposure {v.format_datetime(started)}..{v.format_datetime(ends)} "
                f"lies outside run {run_code} window "
                f"{run['starts_at']}..{run['ends_at']}",
                code="exposure_outside_run_window",
            )
        clash = store.query_one(
            "SELECT id FROM exposures WHERE instrument_code = ? AND status != 'failed' "
            "AND started_at < ? "
            "AND CAST(strftime('%s', started_at) AS INTEGER) + duration_seconds "
            "> CAST(strftime('%s', ?) AS INTEGER) ORDER BY started_at LIMIT 1",
            (instrument_code, v.format_datetime(ends), v.format_datetime(started)),
        )
        if clash is not None:
            raise ConflictError(
                f"instrument {instrument_code} already has exposure {clash['id']} "
                "overlapping this window",
                code="exposure_overlap",
            )
        exposure_id = rc.insert_row(
            store,
            "exposures",
            {
                "run_code": run_code,
                "target_code": target_code,
                "instrument_code": instrument_code,
                "started_at": v.format_datetime(started),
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
        store.audit(
            actor,
            "exposure.create",
            "exposure",
            str(exposure_id),
            {"run": run_code, "target": target_code, "filter": filter_name, "config": config_code},
        )
        return enrich_exposure(rc.fetch_by_id(store, "exposures", exposure_id, "exposure"))


def get_exposure(store: Store, exposure_id: int) -> Row:
    exposure_id = v.require_int(exposure_id, "exposure_id", minimum=1, maximum=10**12)
    return enrich_exposure(rc.fetch_by_id(store, "exposures", exposure_id, "exposure"))


def list_exposures(
    store: Store,
    *,
    run_code: str | None = None,
    target_code: str | None = None,
    instrument_code: str | None = None,
    status: str | None = None,
    config_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    rows, total = rc.paged_table(
        store,
        "exposures",
        equals={
            "run_code": v.optional_code(run_code, "run_code"),
            "target_code": v.optional_code(target_code, "target_code"),
            "instrument_code": v.optional_code(instrument_code, "instrument_code"),
            "status": v.optional_choice(status, EXPOSURE_STATUSES, "status"),
            "config_code": v.optional_code(config_code, "config_code"),
        },
        order_by="started_at, id",
        limit=limit,
        offset=offset,
    )
    return [enrich_exposure(row) for row in rows], total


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
    actor = v.require_actor(actor)
    exposure_id = v.require_int(exposure_id, "exposure_id", minimum=1, maximum=10**12)
    seeing = _seeing(seeing_arcsec)
    airmass_milli = _airmass(airmass)
    notes = v.optional_text(notes, "notes")
    with store.transaction():
        exposure = rc.fetch_by_id(store, "exposures", exposure_id, "exposure")
        rc.check_transition(str(exposure["status"]), status, EXPOSURE_TRANSITIONS, "exposure")
        run = store.fetch("observing_runs", str(exposure["run_code"]), "run")
        if run["status"] not in ("in_progress", "completed"):
            raise StateError(
                f"run {run['code']} is {run['status']}; exposures are marked "
                "captured/failed only while it is in progress or completed",
                code="run_not_in_progress",
            )
        store.conn.execute(
            "UPDATE exposures SET status = ?, "
            "seeing_milli_arcsec = COALESCE(?, seeing_milli_arcsec), "
            "airmass_milli = COALESCE(?, airmass_milli), "
            "notes = CASE WHEN ? != '' THEN ? ELSE notes END, updated_at = ? WHERE id = ?",
            (status, seeing, airmass_milli, notes, notes, rc.now_text(), exposure_id),
        )
        store.audit(
            actor,
            f"exposure.{status}",
            "exposure",
            str(exposure_id),
            {"from": exposure["status"], "run": run["code"]},
        )
        return enrich_exposure(rc.fetch_by_id(store, "exposures", exposure_id, "exposure"))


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
