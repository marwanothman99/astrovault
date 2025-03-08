"""Pointing RMS report: residuals against an acceptance threshold.

The RMS is the square root of the exact integer mean of squared
milli-arcsecond residuals, rounded half-even to whole milli-arcseconds
via high-precision decimal square root, so the same observations
always produce the same figure. A model with no observations is never
accepted.
"""

from __future__ import annotations

from decimal import Decimal, getcontext

from astrovault.declarations_engineering import POINTING_ACCEPTANCE_RMS_MILLI_ARCSEC
from astrovault.errors import refuse
from astrovault.store import Store
from astrovault.validation_numbers import (
    format_milli,
    require_int,
    round_half_even_div,
)
from astrovault.validation_text import require_code


def rms_milli_arcsec(residuals: list[int]) -> int:
    """RMS of milli-arcsecond residuals, half-even to whole milli.

    Decimal square root at 50-digit precision over the exact integer
    sum of squares, so ties and near-ties round deterministically.
    """
    if not residuals:
        raise refuse("insufficient_data", "RMS needs at least one residual")
    getcontext().prec = 50
    mean_square = Decimal(sum(r * r for r in residuals)) / Decimal(len(residuals))
    return int(mean_square.sqrt().to_integral_value(rounding="ROUND_HALF_EVEN"))


def pointing_report(
    store: Store,
    *,
    model_code: str,
    acceptance_rms_milli_arcsec: int = POINTING_ACCEPTANCE_RMS_MILLI_ARCSEC,
) -> dict[str, object]:
    """RMS/max/mean residual for a model against an acceptance threshold."""
    model_code = require_code(model_code, "model_code")
    threshold = require_int(
        acceptance_rms_milli_arcsec,
        "acceptance_rms_milli_arcsec",
        minimum=1,
        maximum=648_000_000,
    )
    model = store.fetch("pointing_models", model_code, "pointing_model")
    row = store.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(residual_milli_arcsec), 0) AS total, "
        "COALESCE(SUM(residual_milli_arcsec * residual_milli_arcsec), 0) AS squares, "
        "MAX(residual_milli_arcsec) AS worst FROM pointing_observations "
        "WHERE model_code = ?",
        (model_code,),
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    count = int(row["n"])
    if count == 0:
        return {
            "model_code": model_code,
            "telescope_code": model["telescope_code"],
            "status": model["status"],
            "observation_count": 0,
            "rms_milli_arcsec": None,
            "rms_arcsec": None,
            "mean_milli_arcsec": None,
            "max_milli_arcsec": None,
            "acceptance_rms_milli_arcsec": threshold,
            "accepted": False,
        }
    getcontext().prec = 50
    rms = int(
        (Decimal(int(row["squares"])) / Decimal(count))
        .sqrt()
        .to_integral_value(rounding="ROUND_HALF_EVEN")
    )
    return {
        "model_code": model_code,
        "telescope_code": model["telescope_code"],
        "status": model["status"],
        "observation_count": count,
        "rms_milli_arcsec": rms,
        "rms_arcsec": format_milli(rms),
        "mean_milli_arcsec": round_half_even_div(int(row["total"]), count),
        "max_milli_arcsec": int(row["worst"]),
        "acceptance_rms_milli_arcsec": threshold,
        "accepted": rms <= threshold,
    }
