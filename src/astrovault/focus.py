"""Focus records and the focus-temperature regression.

Each record is one focus measurement: telescope (and optionally
instrument), exact temperature in tenths of a degree, focus position
in integer steps, image FWHM in milli-arcseconds, and filter. The
regression is ordinary least squares of focus position on temperature
computed with exact rational arithmetic (:class:`~fractions.Fraction`)
from integer sums — slope, intercept, and R-squared are exact
fractions, reported as fraction text plus rounded milli/basis-point
figures, never float approximations. Residual sigma uses the
``n - 2`` denominator; a record is an outlier when its absolute
residual strictly exceeds ``k`` sigma (default k = 3). Fewer than two
records, or records all at one temperature, are a typed
``insufficient_data`` refusal rather than a fabricated line.
"""

from __future__ import annotations

import math
from fractions import Fraction

from astrovault import registry_common as rc
from astrovault.declarations_registry import EXPOSURE_FILTERS
from astrovault.errors import refuse
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    parse_range,
)
from astrovault.validation_numbers import (
    format_milli,
    format_tenths,
    parse_decimal_milli,
    parse_decimal_tenths,
    require_int,
    resolve_exact_unit,
    round_half_even_div,
)
from astrovault.validation_text import (
    optional_code,
    require_actor_code,
    require_choice,
    require_code,
)


def enrich_focus(row: Row) -> Row:
    row["temperature_c"] = format_tenths(int(row["temperature_tenths"]))
    row["fwhm_arcsec"] = format_milli(int(row["fwhm_milli_arcsec"]))
    return row


def record_focus(
    store: Store,
    *,
    actor: str,
    telescope_code: str,
    recorded_at: str,
    temperature_c: str | int | None = None,
    temperature_tenths: int | None = None,
    focus_position: int,
    fwhm_arcsec: str | int | None = None,
    fwhm_milli_arcsec: int | None = None,
    instrument_code: str | None = None,
    filter_name: str | None = None,
) -> Row:
    actor, telescope_code = require_actor_code(actor, telescope_code, "telescope_code")
    instrument = optional_code(instrument_code, "instrument_code")
    recorded = format_datetime(parse_datetime(recorded_at, "recorded_at"))
    tenths = resolve_exact_unit(
        temperature_c, temperature_tenths, parse_decimal_tenths, "temperature_c"
    )
    fwhm = resolve_exact_unit(fwhm_arcsec, fwhm_milli_arcsec, parse_decimal_milli, "fwhm")
    values: dict[str, object] = {
        "telescope_code": telescope_code,
        "instrument_code": instrument,
        "recorded_at": recorded,
        "temperature_tenths": require_int(tenths, "temperature_tenths", minimum=-800, maximum=600),
        "focus_position": require_int(
            focus_position, "focus_position", minimum=-10_000_000, maximum=10_000_000
        ),
        "fwhm_milli_arcsec": require_int(fwhm, "fwhm_milli_arcsec", minimum=1, maximum=100_000),
        "filter_name": (
            require_choice(filter_name, EXPOSURE_FILTERS, "filter")
            if filter_name is not None
            else None
        ),
    }
    with store.transaction():
        store.fetch("telescopes", telescope_code, "telescope")
        if instrument is not None:
            store.fetch("instruments", instrument, "instrument")
        record_id = rc.insert_row(store, "focus_records", values, stamp_updated=False)
        store.audit(
            actor,
            "focus.record",
            "focus_record",
            str(record_id),
            telescope=telescope_code,
            instrument=instrument,
            temperature_tenths=values["temperature_tenths"],
            focus_position=values["focus_position"],
        )
        row = store.query_one("SELECT * FROM focus_records WHERE id = ?", (record_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return enrich_focus(row)


list_focus_records = child_lister(
    "focus_records",
    "recorded_at DESC, id DESC",
    (
        ("telescope_code", None),
        ("instrument_code", None),
        ("filter_name", EXPOSURE_FILTERS),
    ),
    parent=("telescope_code", "telescopes", "telescope"),
    enrich=enrich_focus,
)


def _round_fraction(value: Fraction) -> int:
    """Round an exact fraction half-even to an integer."""
    return round_half_even_div(value.numerator, value.denominator)


def linear_regression(points: list[tuple[int, int]]) -> dict[str, object]:
    """Exact least-squares line for (temperature_tenths, focus) points.

    Returns slope/intercept/R-squared as exact ``Fraction`` objects
    plus residuals aligned with ``points``; callers format for output.
    """
    count = len(points)
    if count < 2:
        raise refuse("insufficient_data", f"focus regression needs at least 2 records, got {count}")
    sum_x = sum(x for x, _y in points)
    sum_y = sum(y for _x, y in points)
    sum_xx = sum(x * x for x, _y in points)
    sum_xy = sum(x * y for x, y in points)
    denominator = count * sum_xx - sum_x * sum_x
    if denominator == 0:
        raise refuse(
            "insufficient_data",
            "focus regression needs records at more than one temperature",
        )
    slope = Fraction(count * sum_xy - sum_x * sum_y, denominator)
    intercept = Fraction(sum_y) / count - slope * Fraction(sum_x) / count
    residuals = [Fraction(y) - (intercept + slope * x) for x, y in points]
    ss_res = sum((r * r for r in residuals), Fraction(0))
    mean_y = Fraction(sum_y, count)
    ss_tot = sum(((Fraction(y) - mean_y) ** 2 for _x, y in points), Fraction(0))
    r_squared = Fraction(1) if ss_tot == 0 else 1 - ss_res / ss_tot
    sigma = math.sqrt(float(ss_res / (count - 2))) if count > 2 else 0.0
    return {
        "count": count,
        "slope": slope,
        "intercept": intercept,
        "r_squared": r_squared,
        "residuals": residuals,
        "sigma_steps": sigma,
    }


def predict_focus(regression: dict[str, object], temperature_tenths: int) -> dict[str, object]:
    """Predicted focus at a temperature, exact fraction plus rounded steps."""
    slope = regression["slope"]
    intercept = regression["intercept"]
    assert isinstance(slope, Fraction) and isinstance(intercept, Fraction)  # noqa: S101
    exact = intercept + slope * temperature_tenths
    return {
        "temperature_tenths": temperature_tenths,
        "temperature_c": format_tenths(temperature_tenths),
        "predicted_focus_position": _round_fraction(exact),
        "predicted_exact": f"{exact.numerator}/{exact.denominator}",
    }


def regression_report(
    store: Store,
    *,
    telescope_code: str,
    instrument_code: str | None = None,
    filter_name: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    predict_temperature_c: str | int | None = None,
    sigma_k: str | int = "3",
) -> dict[str, object]:
    """Regression over a telescope's focus records, with outliers.

    ``sigma_k`` is decimal text (exact milli-units); a record whose
    absolute residual strictly exceeds ``k`` sigma is flagged. The
    slope is reported per degree Celsius (records store tenths).
    """
    telescope_code = require_code(telescope_code, "telescope_code")
    store.fetch("telescopes", telescope_code, "telescope")
    instrument = optional_code(instrument_code, "instrument_code")
    if instrument is not None:
        store.fetch("instruments", instrument, "instrument")
    chosen_filter = (
        require_choice(filter_name, EXPOSURE_FILTERS, "filter") if filter_name is not None else None
    )
    window = parse_range(from_date, to_date)
    k_milli = require_int(
        parse_decimal_milli(sigma_k, "sigma_k"), "sigma_k_milli", minimum=1, maximum=100_000
    )
    rows = store.query(
        "SELECT id, recorded_at, temperature_tenths, focus_position, "
        "fwhm_milli_arcsec FROM focus_records "
        "WHERE telescope_code = :telescope "
        "AND (:instrument IS NULL OR instrument_code = :instrument) "
        "AND (:filter IS NULL OR filter_name = :filter) "
        "AND (:from_ts IS NULL OR recorded_at >= :from_ts) "
        "AND (:to_ts IS NULL OR recorded_at < :to_ts) "
        "ORDER BY recorded_at, id",
        {
            "telescope": telescope_code,
            "instrument": instrument,
            "filter": chosen_filter,
            **window.params(),
        },
    )
    points = [(int(row["temperature_tenths"]), int(row["focus_position"])) for row in rows]
    regression = linear_regression(points)
    slope = regression["slope"]
    intercept = regression["intercept"]
    r_squared = regression["r_squared"]
    residuals = regression["residuals"]
    assert isinstance(slope, Fraction) and isinstance(intercept, Fraction)  # noqa: S101
    assert isinstance(r_squared, Fraction) and isinstance(residuals, list)  # noqa: S101
    sigma = float(regression["sigma_steps"])  # type: ignore[arg-type]
    threshold = Fraction(k_milli, 1000) * Fraction(sigma).limit_denominator(10**12)
    outliers = [
        {
            "id": row["id"],
            "recorded_at": row["recorded_at"],
            "temperature_tenths": row["temperature_tenths"],
            "focus_position": row["focus_position"],
            "residual_steps": f"{residual.numerator}/{residual.denominator}",
            "residual_milli_steps": _round_fraction(residual * 1000),
        }
        for row, residual in zip(rows, residuals, strict=True)
        if sigma > 0 and abs(residual) > threshold
    ]
    report: dict[str, object] = {
        "telescope_code": telescope_code,
        "instrument_code": instrument,
        "filter_name": chosen_filter,
        "filters": window.filters(),
        "record_count": len(rows),
        "slope_steps_per_degree_exact": f"{(slope * 10).numerator}/{(slope * 10).denominator}",
        "slope_milli_steps_per_degree": _round_fraction(slope * 10_000),
        "intercept_exact": f"{intercept.numerator}/{intercept.denominator}",
        "intercept_milli_steps": _round_fraction(intercept * 1000),
        "r_squared_exact": f"{r_squared.numerator}/{r_squared.denominator}",
        "r_squared_bps": _round_fraction(r_squared * 10_000),
        "sigma_milli_steps": round(sigma * 1000),
        "sigma_k": format_milli(k_milli),
        "outlier_count": len(outliers),
        "outliers": outliers,
        "mean_fwhm_milli_arcsec": round_half_even_div(
            sum(int(row["fwhm_milli_arcsec"]) for row in rows), len(rows)
        ),
        "prediction": None,
    }
    if predict_temperature_c is not None:
        tenths = require_int(
            parse_decimal_tenths(predict_temperature_c, "predict_temperature_c"),
            "temperature_tenths",
            minimum=-800,
            maximum=600,
        )
        report["prediction"] = predict_focus(regression, tenths)
    return report
