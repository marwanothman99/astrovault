"""Parallax: annual factors, joint proper-motion fit, distance.

A nearby star's apparent position traces a yearly ellipse as
the Earth orbits: offset = proper motion over time, plus
parallax times an annual factor per coordinate. The factor is
geometry, not a fit parameter. With ``s`` the geocentric unit
vector toward the Sun (the existing ``sun_position``
approximation, about a hundredth of a degree) and the Earth
taken one AU opposite it on a circular orbit, the displacement
in the tangent plane at the target is ``pi * (s . e)`` for each
tangent basis vector ``e`` -- east and north. Eccentricity,
light-time, and aberration are ignored and the payload says so;
at milli-arcsecond parallax precision this is a planning and
triage fit, not a Gaia replacement, and its honesty about that
is the feature.

The fit is three parameters per coordinate -- intercept,
proper motion, parallax -- solved exactly. Annual factors are
quantised to micro-units and epochs/offsets are already
integers, so the design matrix is integer and
``exact_fit.solve_least_squares`` returns exact Fractions.
Fitting each coordinate separately is a documented
simplification: the two parallax estimates are reported beside
their mean, and their disagreement is itself diagnostic (a
binary wobble or a bad season shows up as coordinates that
cannot agree on one parallax). A singular design -- epochs
always in the same season, so parallax and proper motion
cannot be separated -- is refused with its reason, never
regularised into a plausible-looking number.

Distance is exact rational arithmetic: parsecs are
``1000 / parallax_milli_arcsec``, reported as an exact fraction
beside rounded milli-parsecs. Distance modulus and absolute
magnitude follow from it, the logarithm being the one float in
the chain, rounded to milli-magnitudes at the boundary. A
non-positive fitted parallax is reported as fitted -- it is
what the data said -- with distance null and ``ok`` false,
because a negative distance would be a fabrication and hiding
the fit would be worse.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from fractions import Fraction

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import vocab_astrometry as va
from astrovault.astro_bodies import sun_position
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.errors import state
from astrovault.exact_fit import solve_least_squares
from astrovault.position_measurements import series_measurements
from astrovault.store import Store

# Light-years per parsec, stated to the digits the payload uses.
LIGHT_YEARS_PER_PARSEC = Fraction(326_156, 100_000)


def epoch_to_datetime(epoch_micro_year: int) -> datetime:
    """Decimal epoch year to a UTC instant, linear across its year.

    The fraction of the year maps linearly over that calendar
    year's actual length. This is an approximation for the
    annual factor only -- a day of slop moves the factor by
    under two percent of itself -- and never touches stored
    epochs, which stay exact micro-years.
    """
    year, fraction_micro = divmod(epoch_micro_year, 1_000_000)
    start = datetime(year, 1, 1, tzinfo=timezone.utc)
    next_year = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    span = next_year - start
    return start + timedelta(microseconds=span.days * 86_400_000_000 * fraction_micro // 1_000_000)


def parallax_factors(
    ra_microarcsec: int, dec_microarcsec: int, epoch_micro_year: int
) -> tuple[int, int]:
    """Annual parallax factors (east, north) in micro-units.

    ``offset = parallax * factor`` per coordinate, with the
    Earth one AU opposite the approximate Sun direction.
    Quantised to micro-units so the fit design stays integer.
    """
    sun_ra, sun_dec = sun_position(epoch_to_datetime(epoch_micro_year))
    sun = _unit_vector_degrees(sun_ra, sun_dec)
    ra = math.radians(ra_microarcsec / MICROARCSEC_PER_DEGREE)
    dec = math.radians(dec_microarcsec / MICROARCSEC_PER_DEGREE)
    east = (-math.sin(ra), math.cos(ra), 0.0)
    north = (-math.sin(dec) * math.cos(ra), -math.sin(dec) * math.sin(ra), math.cos(dec))
    return (
        ac.round_half_even_float(_dot(sun, east) * 1_000_000),
        ac.round_half_even_float(_dot(sun, north) * 1_000_000),
    )


def _unit_vector_degrees(ra_deg: float, dec_deg: float) -> tuple[float, float, float]:
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    return (math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec))


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def distance_from_parallax_mas(parallax_milli_arcsec: Fraction) -> dict[str, object]:
    """Distance block from an exact parallax in milli-arcseconds."""
    parsecs = Fraction(1000, 1) / parallax_milli_arcsec
    modulus_milli = ac.round_half_even_float((5.0 * math.log10(float(parsecs)) - 5.0) * 1000)
    return {
        "distance_parsecs_exact": ac.fraction_text(parsecs),
        "distance_milli_parsecs": vn.round_half_even_fraction(parsecs * 1000),
        "distance_parsecs": vn.format_milli(vn.round_half_even_fraction(parsecs * 1000)),
        "distance_milli_light_years": vn.round_half_even_fraction(
            parsecs * LIGHT_YEARS_PER_PARSEC * 1000
        ),
        "distance_modulus_milli_mag": modulus_milli,
        "distance_modulus_mag": vn.format_milli(modulus_milli),
    }


def distance_report(
    *,
    parallax: str | int | None = None,
    parallax_milli_arcsec: int | None = None,
    apparent_magnitude: str | int | None = None,
    apparent_magnitude_milli: int | None = None,
) -> dict[str, object]:
    """Distance and modulus from a stated parallax; positive only."""
    mas = ac.parse_parallax_mas(parallax, parallax_milli_arcsec)
    report: dict[str, object] = {
        "parallax_milli_arcsec": mas,
        "parallax_arcsec": vn.format_milli(mas),
        **distance_from_parallax_mas(Fraction(mas)),
    }
    if apparent_magnitude is not None or apparent_magnitude_milli is not None:
        apparent = vn.parse_exact_bounded(
            apparent_magnitude,
            apparent_magnitude_milli,
            vn.parse_decimal_milli,
            "apparent_magnitude",
            minimum=-30_000,
            maximum=40_000,
        )
        modulus = report["distance_modulus_milli_mag"]
        assert isinstance(modulus, int)  # noqa: S101 - built above
        absolute = apparent - modulus
        report["apparent_magnitude_milli"] = apparent
        report["absolute_magnitude_milli"] = absolute
        report["absolute_magnitude"] = vn.format_milli(absolute)
    return report


def _fit_coordinate(
    design: list[tuple[int, int, int]], values: list[int]
) -> tuple[Fraction, Fraction, Fraction, list[Fraction]] | None:
    """Intercept, PM slope, parallax (mas), residuals for one axis."""
    solution = solve_least_squares(design, values)
    if solution is None:
        return None
    intercept, slope, parallax_coefficient = solution
    residuals = [
        Fraction(value) - (intercept + slope * row[1] + parallax_coefficient * row[2])
        for row, value in zip(design, values, strict=True)
    ]
    # Design columns: 1, micro-years, factor micro-units; the
    # parallax coefficient is micro-arcseconds per micro-unit,
    # so milli-arcseconds are coefficient * 1000.
    return intercept, slope, parallax_coefficient * 1000, residuals


def fit_parallax(
    store: Store,
    target_code: str,
    *,
    reference_epoch: str | int | None = None,
    reference_epoch_micro_year: int | None = None,
    include_suspect: bool = False,
    method: str | None = None,
    instrument_code: str | None = None,
) -> dict[str, object]:
    """Joint proper-motion + parallax fit, three parameters per axis."""
    target, rows = series_measurements(
        store,
        target_code,
        include_suspect=include_suspect,
        method=method,
        instrument_code=instrument_code,
    )
    if len(rows) < va.MIN_PARALLAX_POINTS:
        raise state(
            "insufficient_measurements",
            f"parallax needs at least {va.MIN_PARALLAX_POINTS} good measurements; "
            f"{target_code} has {len(rows)}",
        )
    epochs = [int(row["epoch_micro_year"]) for row in rows]
    if max(epochs) - min(epochs) < va.MIN_PARALLAX_SPAN_MICRO_YEARS:
        raise state(
            "insufficient_parallax_span",
            "parallax epochs span under a quarter year; the annual "
            "term cannot be separated from proper motion",
        )
    if reference_epoch is None and reference_epoch_micro_year is None:
        reference = vn.round_half_even_div(sum(epochs), len(epochs))
    else:
        reference = ac.parse_epoch(reference_epoch, reference_epoch_micro_year)
    nominal_ra, nominal_dec = ac.nominal_microarcsec(target)
    factors = [parallax_factors(nominal_ra, nominal_dec, epoch) for epoch in epochs]
    fits: dict[str, tuple[Fraction, Fraction, Fraction, list[Fraction]]] = {}
    for axis, offset_key, factor_index in (
        ("ra", "ra_offset_microarcsec", 0),
        ("dec", "dec_offset_microarcsec", 1),
    ):
        design = [
            (1, epoch - reference, factor[factor_index])
            for epoch, factor in zip(epochs, factors, strict=True)
        ]
        fitted = _fit_coordinate(design, [int(row[offset_key]) for row in rows])
        if fitted is None:
            raise state(
                "degenerate_parallax_design",
                "epochs do not separate parallax from proper motion "
                f"in {axis} (same-season sampling); no fit is stated",
            )
        fits[axis] = fitted
    parallax_ra = fits["ra"][2]
    parallax_dec = fits["dec"][2]
    combined = (parallax_ra + parallax_dec) / 2
    residuals = []
    outliers = 0
    for row, east_residual, north_residual, factor in zip(
        rows, fits["ra"][3], fits["dec"][3], factors, strict=True
    ):
        limit = va.OUTLIER_SIGMA * int(row["uncertainty_milli_arcsec"]) * 1000
        outlier = abs(east_residual) > limit or abs(north_residual) > limit
        outliers += int(outlier)
        residuals.append(
            {
                "measurement_id": row["id"],
                "epoch": row["epoch"],
                "parallax_factor_ra_micro": factor[0],
                "parallax_factor_dec_micro": factor[1],
                "east_residual_microarcsec": vn.round_half_even_fraction(east_residual),
                "north_residual_microarcsec": vn.round_half_even_fraction(north_residual),
                "outlier": outlier,
            }
        )
    report: dict[str, object] = {
        "target": target_code,
        "nominal": ac.sky_payload(nominal_ra, nominal_dec),
        "measurements": len(rows),
        "epoch_first": rows[0]["epoch"],
        "epoch_last": rows[-1]["epoch"],
        "reference_epoch": vn.format_micro(reference),
        "parallax_ra_milli_arcsec": vn.round_half_even_fraction(parallax_ra),
        "parallax_dec_milli_arcsec": vn.round_half_even_fraction(parallax_dec),
        "parallax_milli_arcsec": vn.round_half_even_fraction(combined),
        "parallax_exact_milli_arcsec": ac.fraction_text(combined),
        "parallax_coordinate_disagreement_milli_arcsec": vn.round_half_even_fraction(
            abs(parallax_ra - parallax_dec)
        ),
        "pm_ra_milli_arcsec_per_year": vn.round_half_even_fraction(fits["ra"][1] * 1000),
        "pm_dec_milli_arcsec_per_year": vn.round_half_even_fraction(fits["dec"][1] * 1000),
        "intercept_ra_microarcsec": vn.round_half_even_fraction(fits["ra"][0]),
        "intercept_dec_microarcsec": vn.round_half_even_fraction(fits["dec"][0]),
        "residuals": residuals,
        "outliers": outliers,
        "include_suspect": include_suspect,
        "model": "3 parameters per coordinate (intercept, proper motion, "
        "parallax); circular-orbit Earth opposite approximate Sun; "
        "no eccentricity, aberration, or light-time",
    }
    if combined > 0:
        report.update(distance_from_parallax_mas(combined))
    else:
        report["distance_parsecs"] = None
        report["distance_modulus_mag"] = None
    report["ok"] = combined > 0 and outliers == 0
    return report
