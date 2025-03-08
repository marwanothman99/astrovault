"""Read-only astronomy queries over registry records, for the CLI.

Each query resolves site/target codes through the store (typed
not-found errors), then delegates to the pure astronomy modules.
Outputs round angles to 4 decimals, airmass to 3, illumination percent
to 1, and instants to whole seconds, deterministically.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import astro, astro_bodies, visibility
from astrovault.coordinates import format_ra_sexagesimal
from astrovault.errors import refuse
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    parse_date,
    parse_datetime,
    utc_now,
)
from astrovault.validation_numbers import require_float
from astrovault.validation_text import require_code


def _moment(at: str | None) -> datetime:
    return parse_datetime(at, "at") if at else utc_now()


def _site(store: Store, site_code: str) -> Row:
    return store.fetch("sites", require_code(site_code, "site_code"), "site")


def _target(store: Store, target_code: str) -> Row:
    return store.fetch("targets", require_code(target_code, "target_code"), "target")


def lst_report(
    store: Store,
    *,
    site_code: str | None = None,
    longitude_deg: float | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """GMST/LST at an instant for a site or an explicit longitude."""
    if (site_code is None) == (longitude_deg is None):
        raise refuse("ambiguous_longitude", "give exactly one of site_code or longitude_deg")
    if site_code is not None:
        longitude = float(_site(store, site_code)["longitude_deg"])
    else:
        longitude = require_float(longitude_deg, "longitude_deg", minimum=-180.0, maximum=180.0)
    moment = _moment(at)
    lst = astro.lst_degrees(moment, longitude)
    return {
        "at": astro_bodies.format_instant(moment),
        "site_code": site_code,
        "longitude_deg": longitude,
        "julian_date": astro.rounded(astro.julian_date(moment), 6),
        "gmst_deg": astro.rounded(astro.gmst_degrees(moment)),
        "lst_deg": astro.rounded(lst),
        "lst_hours": astro.rounded(lst / 15.0, 6),
        "lst_sexagesimal": format_ra_sexagesimal(lst),
    }


def altaz_report(
    store: Store,
    *,
    site_code: str,
    target_code: str | None = None,
    ra_deg: float | None = None,
    dec_deg: float | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Altitude/azimuth/hour angle/airmass of a target or raw coordinates."""
    site = _site(store, site_code)
    if target_code is not None:
        if ra_deg is not None or dec_deg is not None:
            raise refuse("ambiguous_coordinate", "give a target or raw coordinates, not both")
        target = _target(store, target_code)
        ra, dec = float(target["ra_deg"]), float(target["dec_deg"])
    else:
        ra = require_float(ra_deg, "ra_deg", minimum=0.0, maximum=360.0)
        if ra >= 360.0:
            raise refuse("out_of_range", f"ra_deg must be below 360: {ra}")
        dec = require_float(dec_deg, "dec_deg", minimum=-90.0, maximum=90.0)
    moment = _moment(at)
    latitude, longitude = float(site["latitude_deg"]), float(site["longitude_deg"])
    altitude, azimuth = astro.altaz(
        moment=moment, latitude_deg=latitude, longitude_deg=longitude, ra_deg=ra, dec_deg=dec
    )
    hour_angle = astro.hour_angle_degrees(moment, longitude, ra)
    return {
        "at": astro_bodies.format_instant(moment),
        "site_code": site_code,
        "target_code": target_code,
        "ra_deg": ra,
        "dec_deg": dec,
        "lst_deg": astro.rounded(astro.lst_degrees(moment, longitude)),
        "hour_angle_deg": astro.rounded(hour_angle),
        "altitude_deg": astro.rounded(altitude),
        "azimuth_deg": astro.rounded(azimuth),
        "airmass": astro.rounded(astro.airmass(altitude), 3) if altitude > 0.0 else None,
        "parallactic_angle_deg": astro.rounded(
            astro.parallactic_angle_degrees(
                latitude_deg=latitude, dec_deg=dec, hour_angle_deg=hour_angle
            )
        ),
    }


def separation_report(store: Store, *, target_a: str, target_b: str) -> dict[str, object]:
    first, second = _target(store, target_a), _target(store, target_b)
    separation = astro.angular_separation_degrees(
        float(first["ra_deg"]),
        float(first["dec_deg"]),
        float(second["ra_deg"]),
        float(second["dec_deg"]),
    )
    return {
        "target_a": target_a,
        "target_b": target_b,
        "separation_deg": astro.rounded(separation),
        "separation_arcmin": astro.rounded(separation * 60.0, 3),
    }


def twilight_query(store: Store, *, site_code: str, on_date: str) -> dict[str, object]:
    site = _site(store, site_code)
    report = astro_bodies.twilight_report(
        float(site["latitude_deg"]), float(site["longitude_deg"]), parse_date(on_date, "date")
    )
    return {"site_code": site_code, **report}


def moon_report(
    store: Store, *, at: str | None = None, target_code: str | None = None
) -> dict[str, object]:
    moment = _moment(at)
    ra, dec = astro_bodies.moon_position(moment)
    report: dict[str, object] = {
        "at": astro_bodies.format_instant(moment),
        "age_days": astro.rounded(astro_bodies.moon_age_days(moment), 3),
        "illumination_percent": astro.rounded(astro_bodies.moon_illumination(moment) * 100.0, 1),
        "phase": astro_bodies.moon_phase_name(moment),
        "ra_deg": astro.rounded(ra),
        "dec_deg": astro.rounded(dec),
        "ra_sexagesimal": format_ra_sexagesimal(ra),
    }
    if target_code is not None:
        target = _target(store, target_code)
        report["target_code"] = target_code
        report["separation_deg"] = astro.rounded(
            astro.angular_separation_degrees(
                ra, dec, float(target["ra_deg"]), float(target["dec_deg"])
            )
        )
    return report


def visibility_query(
    store: Store,
    *,
    target_code: str,
    site_code: str,
    on_date: str,
    min_altitude_deg: float | None = None,
) -> dict[str, object]:
    """Nightly visibility of one target from one site."""
    target, site = _target(store, target_code), _site(store, site_code)
    report = visibility.visibility_report(
        latitude_deg=float(site["latitude_deg"]),
        longitude_deg=float(site["longitude_deg"]),
        ra_deg=float(target["ra_deg"]),
        dec_deg=float(target["dec_deg"]),
        on_date=parse_date(on_date, "date"),
        min_altitude_deg=20.0 if min_altitude_deg is None else min_altitude_deg,
    )
    return {"target_code": target_code, "site_code": site_code, **report}
