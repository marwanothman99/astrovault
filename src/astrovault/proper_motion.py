"""Proper motion: exact linear regression of position against epoch.

East and north offsets from the target's nominal position are
each fitted against decimal epoch by the shared exact-rational
line fit: inputs are integer micro-arcseconds and micro-years,
so the slope -- micro-arcseconds per micro-year, which is
arcseconds per year -- is an exact Fraction, reported rounded
to milli-arcseconds per year beside its exact spelling. The RA
slope is ``mu_alpha*``, the eastward arc rate with the cosine
already in the offsets, matching catalogue convention.

The fit is unweighted and rejects nothing, like every fit in
this system. Uncertainties enter as the outlier yardstick -- a
residual beyond three times a measurement's own stated
uncertainty is flagged, the payload's ``ok`` goes false, and
the CLI exits 1 while outliers stand -- and significance is the
slope over its residual-derived standard error, stated per
coordinate with a three-sigma "significant" word. A two-point
fit is exact by construction and says so; its significance is
null, because zero residuals from two points are arithmetic,
not evidence. A perfect fit through more points likewise
reports null significance rather than infinity.

Prediction evaluates the same fit at a stated epoch and
converts the predicted offsets back to an absolute position
about the nominal. Extrapolation beyond the measured span is
flagged, not refused: predicting next decade's position is
what proper motion is for, and the flag is the honesty. The
reference epoch defaults to the mean measured epoch rounded to
a whole micro-year, so the intercept is the position at the
middle of the evidence rather than an extrapolation to J2000;
either way the payload states it.
"""

from __future__ import annotations

import math

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import vocab_astrometry as va
from astrovault.errors import state
from astrovault.exact_fit import LineFit, fit_line
from astrovault.position_measurements import series_measurements
from astrovault.store import Row, Store

SIGNIFICANCE_SIGMA = 3


def _coordinate_fit(fit: LineFit, axis: str) -> dict[str, object]:
    """One coordinate's slope/intercept/significance payload block."""
    pm_milli = vn.round_half_even_fraction(fit.slope * 1000)
    significance: float | None = None
    degrees_of_freedom = fit.count - 2
    if degrees_of_freedom > 0 and fit.ssr > 0:
        # Var(slope) = SSR/dof / Sxx, and LineFit.denominator is
        # count * Sxx by the normal-equation construction.
        variance = float(fit.ssr) / degrees_of_freedom * fit.count / fit.denominator
        significance = abs(float(fit.slope)) / math.sqrt(variance)
    return {
        f"pm_{axis}_milli_arcsec_per_year": pm_milli,
        f"pm_{axis}_arcsec_per_year": vn.format_milli(pm_milli),
        f"pm_{axis}_exact_arcsec_per_year": ac.fraction_text(fit.slope),
        f"intercept_{axis}_microarcsec": vn.round_half_even_fraction(fit.intercept),
        f"intercept_{axis}_arcsec": vn.format_micro(vn.round_half_even_fraction(fit.intercept)),
        f"rms_{axis}_milli_arcsec": ac.round_half_even_float(fit.rms / 1000.0),
        f"significance_{axis}_milli_sigma": (
            ac.round_half_even_float(significance * 1000) if significance is not None else None
        ),
        f"significant_{axis}": (
            significance >= SIGNIFICANCE_SIGMA if significance is not None else None
        ),
    }


def _fit_series(
    rows: list[Row], reference_micro_year: int
) -> tuple[LineFit, LineFit, list[dict[str, object]]]:
    """East/north exact line fits plus per-measurement residuals."""
    epochs = [int(row["epoch_micro_year"]) - reference_micro_year for row in rows]
    east_fit = fit_line(
        [
            (epoch, int(row["ra_offset_microarcsec"]))
            for epoch, row in zip(epochs, rows, strict=True)
        ]
    )
    north_fit = fit_line(
        [
            (epoch, int(row["dec_offset_microarcsec"]))
            for epoch, row in zip(epochs, rows, strict=True)
        ]
    )
    residuals = []
    for row, east_residual, north_residual in zip(
        rows, east_fit.residuals, north_fit.residuals, strict=True
    ):
        limit = va.OUTLIER_SIGMA * int(row["uncertainty_milli_arcsec"]) * 1000
        residuals.append(
            {
                "measurement_id": row["id"],
                "epoch": row["epoch"],
                "epoch_micro_year": row["epoch_micro_year"],
                "east_residual_microarcsec": vn.round_half_even_fraction(east_residual),
                "north_residual_microarcsec": vn.round_half_even_fraction(north_residual),
                "uncertainty_milli_arcsec": row["uncertainty_milli_arcsec"],
                "outlier": abs(east_residual) > limit or abs(north_residual) > limit,
            }
        )
    return east_fit, north_fit, residuals


def _series_or_refuse(
    store: Store,
    target_code: str,
    *,
    include_suspect: bool,
    method: str | None,
    instrument_code: str | None,
) -> tuple[Row, list[Row]]:
    target, rows = series_measurements(
        store,
        target_code,
        include_suspect=include_suspect,
        method=method,
        instrument_code=instrument_code,
    )
    if len(rows) < va.MIN_PROPER_MOTION_POINTS:
        raise state(
            "insufficient_measurements",
            f"proper motion needs at least {va.MIN_PROPER_MOTION_POINTS} good "
            f"measurements; {target_code} has {len(rows)}",
        )
    if len({int(row["epoch_micro_year"]) for row in rows}) < 2:
        raise state(
            "degenerate_epochs",
            f"all {len(rows)} measurements of {target_code} share one epoch; "
            "no slope can be stated",
        )
    return target, rows


def fit_proper_motion(
    store: Store,
    target_code: str,
    *,
    reference_epoch: str | int | None = None,
    reference_epoch_micro_year: int | None = None,
    include_suspect: bool = False,
    method: str | None = None,
    instrument_code: str | None = None,
) -> dict[str, object]:
    """Proper-motion fit for one target; ``ok`` false while outliers stand."""
    target, rows = _series_or_refuse(
        store,
        target_code,
        include_suspect=include_suspect,
        method=method,
        instrument_code=instrument_code,
    )
    if reference_epoch is None and reference_epoch_micro_year is None:
        reference = vn.round_half_even_div(
            sum(int(row["epoch_micro_year"]) for row in rows), len(rows)
        )
    else:
        reference = ac.parse_epoch(reference_epoch, reference_epoch_micro_year)
    east_fit, north_fit, residuals = _fit_series(rows, reference)
    outliers = [entry for entry in residuals if entry["outlier"]]
    pm_ra = float(east_fit.slope) * 1000.0
    pm_dec = float(north_fit.slope) * 1000.0
    nominal_ra, nominal_dec = ac.nominal_microarcsec(target)
    return {
        "target": target_code,
        "nominal": ac.sky_payload(nominal_ra, nominal_dec),
        "measurements": len(rows),
        "epoch_first": rows[0]["epoch"],
        "epoch_last": rows[-1]["epoch"],
        "reference_epoch": vn.format_micro(reference),
        "reference_epoch_micro_year": reference,
        **_coordinate_fit(east_fit, "ra"),
        **_coordinate_fit(north_fit, "dec"),
        "pm_total_milli_arcsec_per_year": ac.round_half_even_float(math.hypot(pm_ra, pm_dec)),
        "pm_position_angle_deg": f"{math.degrees(math.atan2(pm_ra, pm_dec)) % 360.0:.3f}",
        "exact_two_point_fit": len(rows) == 2,
        "include_suspect": include_suspect,
        "residuals": residuals,
        "outliers": len(outliers),
        "ok": not outliers,
        "model": "unweighted exact-rational line per coordinate; "
        "outlier = residual beyond 3x stated uncertainty; nothing rejected",
    }


def predict_position(
    store: Store,
    target_code: str,
    *,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
    include_suspect: bool = False,
    method: str | None = None,
    instrument_code: str | None = None,
) -> dict[str, object]:
    """Predicted absolute position at one epoch from the PM fit."""
    target, rows = _series_or_refuse(
        store,
        target_code,
        include_suspect=include_suspect,
        method=method,
        instrument_code=instrument_code,
    )
    when = ac.parse_epoch(epoch, epoch_micro_year)
    east_fit, north_fit, _residuals = _fit_series(rows, when)
    east = vn.round_half_even_fraction(east_fit.intercept)
    north = vn.round_half_even_fraction(north_fit.intercept)
    nominal = ac.nominal_microarcsec(target)
    ra, dec = ac.absolute_from_offsets(nominal, east, north)
    first, last = int(rows[0]["epoch_micro_year"]), int(rows[-1]["epoch_micro_year"])
    return {
        "target": target_code,
        "epoch": vn.format_micro(when),
        "epoch_micro_year": when,
        "measurements": len(rows),
        "epoch_first": rows[0]["epoch"],
        "epoch_last": rows[-1]["epoch"],
        "extrapolated": when < first or when > last,
        "east_offset_microarcsec": east,
        "north_offset_microarcsec": north,
        "east_offset_arcsec": vn.format_micro(east),
        "north_offset_arcsec": vn.format_micro(north),
        **ac.sky_payload(ra, dec),
        "pm_ra_milli_arcsec_per_year": vn.round_half_even_fraction(east_fit.slope * 1000),
        "pm_dec_milli_arcsec_per_year": vn.round_half_even_fraction(north_fit.slope * 1000),
        "model": "proper-motion line evaluated at the stated epoch; " "parallax not included",
    }
