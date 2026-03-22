"""Transform reports through a named astrometric solution.

Pixel-to-sky, sky-to-pixel, and footprint are reads: they answer
through any solution, draft included, because inspecting a
draft's footprint is how it earns activation. Every payload
states the solution's status and whether it is the active
transform, so a script never mistakes a draft answer for the
adopted one. Sky-to-pixel refuses positions behind the tangent
plane (in ``wcs``) rather than folding them onto pixels they do
not occupy, and reports whether the pixel it found lies inside
the image -- outside is a legitimate answer about a neighbouring
field, flagged rather than refused. The projection words ride
in every payload: gnomonic, no distortion terms, so a consumer
comparing against a distortion-corrected pipeline knows exactly
which model produced the number.
"""

from __future__ import annotations

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault.astrometric_solutions import get_solution
from astrovault.coordinates import SkyPosition, resolve_sky_position
from astrovault.store import Row, Store
from astrovault.wcs import WcsSolution


def _transform_head(store: Store, code: str) -> tuple[Row, WcsSolution, dict[str, object]]:
    row = get_solution(store, code)
    head: dict[str, object] = {
        "solution": row["code"],
        "solution_status": row["status"],
        "active": row["status"] == "active",
        "reference_catalogue": row["reference_catalogue"],
    }
    return row, WcsSolution.from_row(row), head


def pixel_to_sky_report(
    store: Store,
    code: str,
    *,
    x: str | int | None = None,
    x_milli: int | None = None,
    y: str | int | None = None,
    y_milli: int | None = None,
) -> dict[str, object]:
    """Sky position of one pixel through a named solution."""
    _row, wcs, head = _transform_head(store, code)
    x_value = ac.parse_pixel(x, x_milli, "x")
    y_value = ac.parse_pixel(y, y_milli, "y")
    ra, dec = wcs.pixel_to_sky(x_value, y_value)
    xi, eta = wcs.tangent_offsets_arcsec(x_value, y_value)
    return {
        **head,
        "x_milli": x_value,
        "y_milli": y_value,
        "x": vn.format_milli(x_value),
        "y": vn.format_milli(y_value),
        "tangent_xi_arcsec": f"{xi:.3f}",
        "tangent_eta_arcsec": f"{eta:.3f}",
        **ac.sky_payload(ra, dec),
        "projection": "gnomonic (TAN), no distortion terms",
    }


def sky_to_pixel_report(
    store: Store,
    code: str,
    *,
    ra_deg: str | int | None = None,
    dec_deg: str | int | None = None,
    ra_sexagesimal: str | None = None,
    dec_sexagesimal: str | None = None,
    ra_microarcsec: int | None = None,
    dec_microarcsec: int | None = None,
) -> dict[str, object]:
    """Pixel of one sky position through a named solution."""
    _row, wcs, head = _transform_head(store, code)
    position = resolve_sky_position(
        SkyPosition(
            ra_deg=ra_deg,
            dec_deg=dec_deg,
            ra_sexagesimal=ra_sexagesimal,
            dec_sexagesimal=dec_sexagesimal,
            ra_microarcsec=ra_microarcsec,
            dec_microarcsec=dec_microarcsec,
        )
    )
    x_value, y_value = wcs.sky_to_pixel(position["ra_microarcsec"], position["dec_microarcsec"])
    inside = (
        500 <= x_value <= wcs.image_width_pixels * 1000 + 500
        and 500 <= y_value <= wcs.image_height_pixels * 1000 + 500
    )
    return {
        **head,
        **ac.sky_payload(position["ra_microarcsec"], position["dec_microarcsec"]),
        "x_milli": x_value,
        "y_milli": y_value,
        "x": vn.format_milli(x_value),
        "y": vn.format_milli(y_value),
        "inside_image": inside,
        "projection": "gnomonic (TAN), no distortion terms",
    }


def footprint_report(store: Store, code: str) -> dict[str, object]:
    """Field footprint: corners, centre, spherical and planar area."""
    _row, wcs, head = _transform_head(store, code)
    return {**head, **wcs.footprint()}
