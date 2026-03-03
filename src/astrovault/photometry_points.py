"""Photometry points: the measured magnitude series.

One point is one target measured at one instant in one filter on
one instrument, with its uncertainty and quality flag. The
unique key (target, instant, filter, instrument) makes a second
point at the same instant a conflict, not a silent average: two
reductions of one frame disagreeing is a fact an operator
resolves by correcting the quality flag or the notes, never by
the database keeping both and analysis picking one. Points are
never deleted for the same reason -- a condemned point becomes
``rejected`` and stays as history, so a light curve published
last season remains reproducible from the stored rows.

A linked exposure must belong to the same target and instrument
and carry the same filter when it states one; provenance that
contradicts the point is refused rather than stored beside it.
Analysis reads ``good`` points by default (``suspect`` only on
request, ``rejected`` never), through :func:`series_points`, so
every analysis surface excludes the same rows.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_photometry as vp
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.photometry_common import (
    optional_filter,
    parse_airmass,
    parse_magnitude,
    parse_uncertainty,
    require_filter,
    require_photometry_instrument,
)
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.spectroscopy_common import fetch_optional_parent
from astrovault.store import Row, Store


def enrich_point(row: Row) -> Row:
    """Decimal magnitude text beside the stored milli-magnitudes."""
    row["magnitude"] = vn.format_milli(int(row["magnitude_milli"]))
    row["uncertainty"] = vn.format_milli(int(row["uncertainty_milli"]))
    airmass = row.get("airmass_milli")
    row["airmass"] = vn.format_milli(int(airmass)) if airmass is not None else None
    return row


def record_point(
    store: Store,
    *,
    actor: str,
    target_code: str,
    observed_at: str,
    filter_name: str,
    magnitude: str | int | None = None,
    magnitude_milli: int | None = None,
    uncertainty: str | int | None = None,
    uncertainty_milli: int | None = None,
    instrument_code: str,
    exposure_id: int | None = None,
    quality: str = "good",
    airmass: str | int | None = None,
    airmass_milli: int | None = None,
    notes: str = "",
) -> Row:
    """Record one photometry point, audited."""
    actor = vt.require_actor(actor)
    target_code = vt.require_code(target_code, "target_code")
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    instant = parse_at(observed_at, "observed_at")
    values: dict[str, object] = {
        "target_code": target_code,
        "observed_at": instant,
        "filter_name": require_filter(filter_name),
        "magnitude_milli": parse_magnitude(magnitude, magnitude_milli),
        "uncertainty_milli": parse_uncertainty(uncertainty, uncertainty_milli),
        "instrument_code": instrument_code,
        "exposure_id": vn.optional_id(exposure_id, "exposure_id"),
        "quality": vt.require_choice(quality, vp.POINT_QUALITIES, "quality"),
        "airmass_milli": parse_airmass(airmass, airmass_milli),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("targets", target_code, "target")
        require_photometry_instrument(store, instrument_code, "photometry points")
        if exposure_id is not None:
            exposure = fetch_by_id(store, "exposures", exposure_id, "exposure")
            if exposure["target_code"] != target_code or (
                exposure["instrument_code"] != instrument_code
            ):
                raise state(
                    "exposure_mismatch",
                    f"exposure {exposure_id} is {exposure['target_code']} on "
                    f"{exposure['instrument_code']}, not {target_code} on {instrument_code}",
                )
            if exposure["filter_name"] not in (None, values["filter_name"]):
                raise state(
                    "exposure_mismatch",
                    f"exposure {exposure_id} used filter {exposure['filter_name']}, "
                    f"not {values['filter_name']}",
                )
        duplicate = store.query_one(
            "SELECT id FROM photometry_points WHERE target_code = ? AND observed_at = ? "
            "AND filter_name = ? AND instrument_code = ?",
            (target_code, instant, values["filter_name"], instrument_code),
        )
        if duplicate is not None:
            raise conflict(
                "photometry_point_exists",
                f"{target_code} already has a {values['filter_name']} point at {instant} "
                f"on {instrument_code} (id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "photometry_points",
            values,
            actor,
            "photometry.record",
            target=target_code,
            filter_name=values["filter_name"],
            magnitude_milli=values["magnitude_milli"],
            quality=values["quality"],
        )
        return enrich_point(row)


def get_point(store: Store, point_id: int) -> Row:
    """One point by id."""
    return enrich_point(
        fetch_by_id(store, "photometry_points", vn.require_id(point_id, "id"), "photometry_point")
    )


def list_points(
    store: Store,
    *,
    target_code: str | None = None,
    instrument_code: str | None = None,
    filter_name: str | None = None,
    quality: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged points, oldest first; named parents must exist."""
    target = fetch_optional_parent(store, target_code, "target_code", "targets", "target")
    instrument = fetch_optional_parent(
        store, instrument_code, "instrument_code", "instruments", "instrument"
    )
    rows, total = rc.paged_table(
        store,
        "photometry_points",
        equals={
            "target_code": target,
            "instrument_code": instrument,
            "filter_name": optional_filter(filter_name),
            "quality": vt.optional_choice(quality, vp.POINT_QUALITIES, "quality"),
        },
        order_by="observed_at, id",
        page=(limit, offset),
    )
    return [enrich_point(row) for row in rows], total


def update_point(
    store: Store,
    *,
    actor: str,
    point_id: int,
    quality: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a point's quality flag or notes; the measurement is fixed.

    Condemning a point is the ``rejected`` flag, recorded with
    the actor who condemned it; the magnitude itself never
    changes after recording, so analysis stays reproducible.
    """
    actor = vt.require_actor(actor)
    point_id = vn.require_id(point_id, "id")
    changes: dict[str, object] = {}
    if quality is not None:
        changes["quality"] = vt.require_choice(quality, vp.POINT_QUALITIES, "quality")
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        fetch_by_id(store, "photometry_points", point_id, "photometry_point")
        rc.update_row(store, "photometry_points", point_id, changes)
        store.audit_action(actor, "photometry.update", str(point_id), fields=sorted(changes))
        return enrich_point(fetch_by_id(store, "photometry_points", point_id, "photometry_point"))


def series_points(
    store: Store,
    target_code: str,
    filter_name: str,
    *,
    instrument_code: str | None = None,
    include_suspect: bool = False,
) -> list[Row]:
    """One target's analysable series in one filter, oldest first.

    ``good`` points always, ``suspect`` only when asked,
    ``rejected`` never -- the single exclusion rule every
    light-curve surface shares. Capped at the declared analysis
    bound; a longer series is refused with the count shown
    rather than silently truncated.
    """
    target_code = vt.require_code(target_code, "target_code")
    store.fetch("targets", target_code, "target")
    instrument = fetch_optional_parent(
        store, instrument_code, "instrument_code", "instruments", "instrument"
    )
    qualities = ("good", "suspect") if include_suspect else ("good",)
    rows = store.query(
        "SELECT * FROM photometry_points WHERE target_code = ? AND filter_name = ? "
        "AND quality IN (?, ?) AND (? IS NULL OR instrument_code = ?) "
        "ORDER BY observed_at, id",
        (
            target_code,
            require_filter(filter_name),
            qualities[0],
            qualities[-1],
            instrument,
            instrument,
        ),
    )
    if len(rows) > vp.MAX_ANALYSIS_POINTS:
        raise state(
            "too_many_points",
            f"light-curve analysis judges at most {vp.MAX_ANALYSIS_POINTS} points; "
            f"{target_code} has {len(rows)} in filter {filter_name}",
        )
    return rows
