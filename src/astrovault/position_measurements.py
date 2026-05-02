"""Position measurements: the series proper motion and parallax fit.

One measurement is one target at one decimal epoch, with an
absolute position in micro-arcseconds, an uncertainty in
milli-arcseconds, the method that earned it, and a quality flag.
It arrives in one of two spellings -- absolute coordinates, or
east/north offsets from the target's nominal catalogue position
-- never both, never neither, and the stored row keeps the
offsets as given when that was the spelling, so a differential
series remains visibly differential. The absolute position is
always stored, resolved at record time: fits read one column
pair regardless of how each point arrived, and the nominal the
offsets hung from is the catalogue position of record, stated
in analysis payloads.

Duplicates -- same target, epoch, method, and instrument -- are
conflicts naming the existing row. Two methods at one epoch are
two measurements and both stand; the same method re-ingested is
a pipeline that already ran. Measurements are never deleted:
a condemned point becomes ``rejected`` and stays as history, so
a published proper motion remains reproducible after the point
that anchored it is disowned. Analysis reads ``good``
measurements, ``suspect`` only on request, ``rejected`` never,
through :func:`series_measurements`, so proper-motion and
parallax fits exclude the same rows.

An instrument citation must be a position-measuring kind and
not retired; a catalogue position cites none. A solution
citation ties the measurement to the transform its pixels were
read through, and that solution need not still be active --
superseded is exactly the state of the transform last season's
positions were measured with, and the citation is provenance,
not endorsement.
"""

from __future__ import annotations

from typing import TypedDict, cast

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_astrometry as va
from astrovault.errors import conflict, refuse, state
from astrovault.registry_list import paged_table
from astrovault.registry_write import apply_notes_update, fetch_by_id, insert_audited_row
from astrovault.spectroscopy_common import fetch_optional_parent, fetch_target_instrument_filters
from astrovault.store import Row, Store


class SeriesOptions(TypedDict, total=False):
    """Fit-series selection and reference epoch, as keyword arguments."""

    reference_epoch: str | int | None
    reference_epoch_micro_year: int | None
    include_suspect: bool
    method: str | None
    instrument_code: str | None


def series_reference(rows: list[Row], options: SeriesOptions) -> int:
    """Stated reference epoch, else the mean measured epoch."""
    if options.get("reference_epoch") is None and options.get("reference_epoch_micro_year") is None:
        return vn.round_half_even_div(sum(int(row["epoch_micro_year"]) for row in rows), len(rows))
    return ac.parse_epoch(options.get("reference_epoch"), options.get("reference_epoch_micro_year"))


def enrich_measurement(row: Row, target: Row | None = None) -> Row:
    """Decimal spellings and offsets beside the stored integers."""
    ac.enrich_sky(row)
    row["epoch"] = vn.format_micro(int(row["epoch_micro_year"]))
    row["uncertainty_arcsec"] = vn.format_milli(int(row["uncertainty_milli_arcsec"]))
    east, north = row.get("ra_offset_microarcsec"), row.get("dec_offset_microarcsec")
    if east is None and target is not None:
        east, north = ac.offsets_from_absolute(
            ac.nominal_microarcsec(target),
            int(row["ra_microarcsec"]),
            int(row["dec_microarcsec"]),
        )
        row["ra_offset_microarcsec"], row["dec_offset_microarcsec"] = east, north
        row["offsets_derived"] = True
    else:
        row["offsets_derived"] = False
    row["ra_offset_arcsec"] = vn.format_micro(int(east)) if east is not None else None
    row["dec_offset_arcsec"] = vn.format_micro(int(north)) if north is not None else None
    return row


def _resolve_position(
    target: Row,
    spellings: ac.PositionSpellings,
    *,
    ra_offset: str | int | None,
    ra_offset_microarcsec: int | None,
    dec_offset: str | int | None,
    dec_offset_microarcsec: int | None,
) -> tuple[int, int, int | None, int | None]:
    """Absolute position plus given offsets, from exactly one spelling."""
    absolute_given = any(value is not None for value in spellings.values())
    offset_given = any(
        value is not None
        for value in (ra_offset, ra_offset_microarcsec, dec_offset, dec_offset_microarcsec)
    )
    if absolute_given == offset_given:
        raise refuse(
            "ambiguous_position" if absolute_given else "position_required",
            "give either an absolute position or east/north offsets, not both or neither",
        )
    if absolute_given:
        ra, dec = ac.resolve_spellings(spellings)
        return ra, dec, None, None
    east = ac.parse_offset(ra_offset, ra_offset_microarcsec, "ra_offset")
    north = ac.parse_offset(dec_offset, dec_offset_microarcsec, "dec_offset")
    ra, dec = ac.absolute_from_offsets(ac.nominal_microarcsec(target), east, north)
    return ra, dec, east, north


def record_measurement(
    store: Store,
    *,
    actor: str,
    target_code: str,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
    ra_offset: str | int | None = None,
    ra_offset_microarcsec: int | None = None,
    dec_offset: str | int | None = None,
    dec_offset_microarcsec: int | None = None,
    uncertainty: str | int | None = None,
    uncertainty_milli_arcsec: int | None = None,
    instrument_code: str | None = None,
    method: str,
    quality: str = "good",
    solution_code: str | None = None,
    notes: str = "",
    **spellings: object,
) -> Row:
    """Record one position measurement, audited."""
    actor = vt.require_actor(actor)
    target_code = vt.require_code(target_code, "target_code")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    solution_code = vt.optional_code(solution_code, "solution_code")
    epoch_value = ac.parse_epoch(epoch, epoch_micro_year)
    method = vt.require_choice(method, va.POSITION_METHODS, "method")
    quality = vt.require_choice(quality, va.POSITION_QUALITIES, "quality")
    uncertainty_value = ac.parse_uncertainty_mas(uncertainty, uncertainty_milli_arcsec)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        target = store.fetch("targets", target_code, "target")
        if instrument_code is not None:
            ac.require_position_instrument(store, instrument_code)
        if solution_code is not None:
            store.fetch("astrometric_solutions", solution_code, "astrometric_solution")
        ra, dec, east, north = _resolve_position(
            target,
            cast(ac.PositionSpellings, spellings),
            ra_offset=ra_offset,
            ra_offset_microarcsec=ra_offset_microarcsec,
            dec_offset=dec_offset,
            dec_offset_microarcsec=dec_offset_microarcsec,
        )
        duplicate = store.query_one(
            "SELECT id FROM position_measurements WHERE target_code = ? "
            "AND epoch_micro_year = ? AND method = ? AND instrument_code IS ?",
            (target_code, epoch_value, method, instrument_code),
        )
        if duplicate is not None:
            raise conflict(
                "position_measurement_exists",
                f"{target_code} already has a {method} measurement at epoch "
                f"{vn.format_micro(epoch_value)} on {instrument_code or 'no instrument'} "
                f"(id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "position_measurements",
            {
                "target_code": target_code,
                "epoch_micro_year": epoch_value,
                "ra_microarcsec": ra,
                "dec_microarcsec": dec,
                "ra_offset_microarcsec": east,
                "dec_offset_microarcsec": north,
                "uncertainty_milli_arcsec": uncertainty_value,
                "instrument_code": instrument_code,
                "method": method,
                "quality": quality,
                "solution_code": solution_code,
                "notes": notes,
            },
            actor,
            "position.record",
            target=target_code,
            epoch_micro_year=epoch_value,
            method=method,
            quality=quality,
        )
        return enrich_measurement(row, target)


def get_measurement(store: Store, measurement_id: int) -> Row:
    """One measurement by id, offsets derived when not given."""
    row = fetch_by_id(
        store, "position_measurements", vn.require_id(measurement_id, "id"), "position_measurement"
    )
    return enrich_measurement(row, store.fetch("targets", str(row["target_code"]), "target"))


def list_measurements(
    store: Store,
    *,
    target_code: str | None = None,
    instrument_code: str | None = None,
    method: str | None = None,
    quality: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged measurements, epoch order; named parents must exist."""
    target, instrument = fetch_target_instrument_filters(store, target_code, instrument_code)
    rows, total = paged_table(
        store,
        "position_measurements",
        equals={
            "target_code": target,
            "instrument_code": instrument,
            "method": vt.optional_choice(method, va.POSITION_METHODS, "method"),
            "quality": vt.optional_choice(quality, va.POSITION_QUALITIES, "quality"),
        },
        order_by="epoch_micro_year, id",
        page=(limit, offset),
    )
    targets = {
        str(row["target_code"]): store.fetch("targets", str(row["target_code"]), "target")
        for row in rows
    }
    return [enrich_measurement(row, targets[str(row["target_code"])]) for row in rows], total


def update_measurement(
    store: Store,
    *,
    actor: str,
    measurement_id: int,
    quality: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a measurement's quality flag or notes; position is fixed."""
    actor = vt.require_actor(actor)
    measurement_id = vn.require_id(measurement_id, "id")
    changes: dict[str, object] = {}
    if quality is not None:
        changes["quality"] = vt.require_choice(quality, va.POSITION_QUALITIES, "quality")
    row = apply_notes_update(
        store,
        actor,
        measurement_id,
        changes,
        notes,
        table="position_measurements",
        label="position_measurement",
        action="position.update",
        enrich=lambda updated: updated,
    )
    return enrich_measurement(row, store.fetch("targets", str(row["target_code"]), "target"))


def series_measurements(
    store: Store, target_code: str, **raw_options: object
) -> tuple[Row, list[Row]]:
    """One target's analysable series, epoch order, with its target row.

    ``good`` measurements always, ``suspect`` only when asked,
    ``rejected`` never -- the single exclusion rule every fit
    shares. Capped at the declared analysis bound; a longer
    series is refused with the count shown, never truncated.
    """
    options = cast(SeriesOptions, raw_options)
    target_code = vt.require_code(target_code, "target_code")
    target = store.fetch("targets", target_code, "target")
    instrument = fetch_optional_parent(
        store, options.get("instrument_code"), "instrument_code", "instruments", "instrument"
    )
    qualities = ("good", "suspect") if options.get("include_suspect") else ("good",)
    method = options.get("method")
    rows = store.query(
        "SELECT * FROM position_measurements WHERE target_code = ? "
        "AND quality IN (?, ?) AND (? IS NULL OR method = ?) "
        "AND (? IS NULL OR instrument_code = ?) "
        "ORDER BY epoch_micro_year, id",
        (
            target_code,
            qualities[0],
            qualities[-1],
            vt.optional_choice(method, va.POSITION_METHODS, "method"),
            method,
            instrument,
            instrument,
        ),
    )
    if len(rows) > va.MAX_ANALYSIS_MEASUREMENTS:
        raise state(
            "too_many_measurements",
            f"position analysis judges at most {va.MAX_ANALYSIS_MEASUREMENTS} "
            f"measurements; {target_code} has {len(rows)}",
        )
    return target, [enrich_measurement(row, target) for row in rows]
