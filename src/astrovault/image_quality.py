"""Image-quality readings: seeing, ellipticity, sky, extinction.

One reading scopes to a site and optionally a telescope there — a DIMM
belongs to the site, a science-frame measurement to the telescope that
took it. Seeing is required; ellipticity, sky brightness, and
extinction are recorded when the source measures them. Quantities are
exact milli-units (decimal text in, fractions of a thousandth
refused). A reading may link the environmental reading taken at the
same site and instant, which is also how the nightly seeing/wind
correlation pairs its samples, so a link to another site or instant
is refused rather than stored as false provenance. One reading per
site, telescope, instant, and source: two values for one moment from
one source cannot both be the record.

Decimal text is parsed into exact milli-units and a fraction of a
thousandth is refused rather than rounded, because a seeing of
0.8001 arcseconds is a unit error, not a measurement. Ellipticity
is a milli-unit fraction of one, sky brightness is
milli-magnitudes per square arcsecond, and extinction is
milli-magnitudes per airmass, matching the units throughput
measurements and the exposure calculator already speak. Readings
list newest first with site, telescope, and source filters; the
nightly statistics themselves live in ``iq_reports``, so recording
a reading never has to know how a night is judged.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import vocab_optics as vo
from astrovault.errors import conflict, missing
from astrovault.facility_common import parse_at
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row
from astrovault.store import Row, Store
from astrovault.telescopes import require_telescope_at_site
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor,
    require_choice,
    require_code,
)


def enrich_iq(row: Row) -> Row:
    """Attach decimal text beside the milli-units that were measured."""
    row["seeing_arcsec"] = vn.format_milli(int(row["seeing_milli_arcsec"]))
    for column, label in (
        ("ellipticity_milli", "ellipticity"),
        ("sky_brightness_milli_mag_per_arcsec2", "sky_brightness"),
        ("extinction_milli_mag_per_airmass", "extinction"),
    ):
        value = row[column]
        row[label] = vn.format_milli(int(value)) if value is not None else None
    return row


def _optional_milli(
    text: str | int | None,
    exact: int | None,
    field: str,
    minimum: int,
    maximum: int,
) -> int | None:
    if text is None and exact is None:
        return None
    return vn.parse_exact_bounded(
        text, exact, vn.parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def record_iq_reading(
    store: Store,
    *,
    actor: str,
    site_code: str,
    recorded_at: str,
    source: str,
    seeing: str | int | None = None,
    seeing_milli_arcsec: int | None = None,
    telescope_code: str | None = None,
    ellipticity: str | int | None = None,
    ellipticity_milli: int | None = None,
    sky_brightness: str | int | None = None,
    sky_brightness_milli_mag_per_arcsec2: int | None = None,
    extinction: str | int | None = None,
    extinction_milli_mag_per_airmass: int | None = None,
    environmental_reading_id: int | None = None,
    notes: str = "",
) -> Row:
    actor = require_actor(actor)
    site_code = require_code(site_code, "site_code")
    telescope_code = optional_code(telescope_code, "telescope_code")
    source = require_choice(source, vo.IQ_SOURCES, "source")
    at = parse_at(recorded_at, "recorded_at")
    linked = vn.optional_id(environmental_reading_id, "environmental_reading_id")
    values: dict[str, object] = {
        "site_code": site_code,
        "telescope_code": telescope_code,
        "recorded_at": at,
        "seeing_milli_arcsec": vn.parse_exact_bounded(
            seeing,
            seeing_milli_arcsec,
            vn.parse_decimal_milli,
            "seeing",
            minimum=vo.IQ_MIN_SEEING_MILLI_ARCSEC,
            maximum=vo.IQ_MAX_SEEING_MILLI_ARCSEC,
        ),
        "ellipticity_milli": _optional_milli(
            ellipticity, ellipticity_milli, "ellipticity", 0, vo.IQ_MAX_ELLIPTICITY_MILLI
        ),
        "sky_brightness_milli_mag_per_arcsec2": _optional_milli(
            sky_brightness,
            sky_brightness_milli_mag_per_arcsec2,
            "sky_brightness",
            vo.IQ_MIN_SKY_BRIGHTNESS_MILLI_MAG,
            vo.IQ_MAX_SKY_BRIGHTNESS_MILLI_MAG,
        ),
        "extinction_milli_mag_per_airmass": _optional_milli(
            extinction,
            extinction_milli_mag_per_airmass,
            "extinction",
            0,
            vo.MAX_EXTINCTION_MILLI_MAG_PER_AIRMASS,
        ),
        "source": source,
        "environmental_reading_id": linked,
        "notes": optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        if telescope_code is not None:
            require_telescope_at_site(store, site_code, telescope_code)
        if linked is not None:
            reading = store.query_one(
                "SELECT site_code, recorded_at FROM environmental_readings WHERE id = ?",
                (linked,),
            )
            if reading is None:
                raise missing(
                    "environmental_reading_not_found",
                    f"environmental reading not found: {linked}",
                )
            if reading["site_code"] != site_code or reading["recorded_at"] != at:
                raise conflict(
                    "environmental_reading_mismatch",
                    f"environmental reading {linked} is {reading['site_code']} "
                    f"at {reading['recorded_at']}, not {site_code} at {at}",
                )
        duplicate = store.query_one(
            "SELECT id FROM image_quality_readings WHERE site_code = ? "
            "AND IFNULL(telescope_code, '') = IFNULL(?, '') "
            "AND recorded_at = ? AND source = ?",
            (site_code, telescope_code, at, source),
        )
        if duplicate is not None:
            raise conflict(
                "image_quality_reading_exists",
                f"site {site_code} already has a {source} image-quality " f"reading at {at}",
            )
        row = insert_audited_row(
            store,
            "image_quality_readings",
            values,
            actor,
            "image_quality.record",
            site=site_code,
            telescope=telescope_code,
            source=source,
            recorded_at=at,
            seeing_milli_arcsec=values["seeing_milli_arcsec"],
        )
        return enrich_iq(row)


def get_iq_reading(store: Store, reading_id: int) -> Row:
    row = fetch_by_id(
        store, "image_quality_readings", vn.require_id(reading_id, "id"), "image_quality_reading"
    )
    return enrich_iq(row)


list_iq_readings = child_lister(
    "image_quality_readings",
    "recorded_at DESC, id DESC",
    (("site_code", None), ("telescope_code", None), ("source", vo.IQ_SOURCES)),
    parent=("site_code", "sites", "site"),
    enrich=enrich_iq,
)
