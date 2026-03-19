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

A point is a fact about a night
------------------------------
A recorded point's magnitude, uncertainty, filter, instrument,
and instant never change. What may change is its quality flag
and notes: condemning a point is the ``rejected`` flag with the
actor recorded, not a deletion and not an edit of the value.
That immutability is what makes every downstream number --
calibration offsets, variability statistics, classification --
reproducible from the stored rows at any later date, and what
makes a published light curve auditable point by point.

Provenance must agree
---------------------
A point may cite the exposure it was measured from, and when
it does, the exposure must be the same target on the same
instrument in a compatible filter. Provenance that contradicts
the measurement is refused rather than stored beside it,
because contradictory provenance is worse than none: it sends
the next investigator to the wrong frame with confidence.
Duplicate points -- same target, instant, filter, and
instrument -- are conflicts naming the existing row, so a
pipeline re-ingesting a night learns it already did, instead of
doubling every point and halving every uncertainty's meaning.

Airmass is recorded, not derived
--------------------------------
Airmass arrives with the point or not at all; the system does
not compute it from coordinates and instant, because the
pipeline that measured the point knows the telescope's actual
pointing and the refraction model it used. Extinction fits use
the recorded airmass and report how many points lacked one, so
a fit resting on a subset says so.

Listing order and filters
-------------------------
Points list oldest first, because a light curve is read in
time order and a list that presented newest first would make
every consumer reverse it. Filters by target, instrument,
filter, and quality compose, and a named target or instrument
must exist -- listing points of a ghost target is a typed
not-found, not an empty page that looks like a quiet star.
The page total counts with the same filters, so a script
paging a season of points knows the size of what it is
walking.

Quality updates are audited with actor
-------------------------------------
Condemning or clearing a point records who did it, because a
light curve's shape depends on those decisions and a later
investigator must be able to ask the person, not just the
database. The audit entry names the point and the fields
changed; the flag itself is in the row.

Duplicates name the existing row
--------------------------------
A duplicate point conflict carries the existing row's id, so a
pipeline that re-ingests a night can verify the point is
already stored rather than guessing. The conflict is
information, phrased as a refusal because the write did not
happen.

Provenance that agrees is stored
--------------------------------
A point citing an exposure of the same target, instrument, and
filter keeps that citation, so the measurement can be traced to
its frame. Agreement is checked, not assumed, and the stored
citation is therefore evidence rather than decoration.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_photometry as vp
from astrovault.errors import conflict, state
from astrovault.exposures import require_exposure_match
from astrovault.facility_common import parse_at
from astrovault.photometry_common import (
    optional_filter,
    parse_airmass,
    parse_magnitude,
    parse_uncertainty,
    require_filter,
    require_photometry_instrument,
)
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
            exposure = require_exposure_match(store, exposure_id, target_code, instrument_code)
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
        row = rc.insert_audited_row(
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
        rc.fetch_by_id(
            store, "photometry_points", vn.require_id(point_id, "id"), "photometry_point"
        )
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
    return rc.apply_notes_update(
        store,
        actor,
        point_id,
        changes,
        notes,
        table="photometry_points",
        label="photometry_point",
        action="photometry.update",
        enrich=enrich_point,
    )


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
