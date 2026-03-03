"""Shared photometry checks: instruments, magnitudes, exact medians.

Points, comparison stars, standards, and light-curve analysis all
attach to an instrument that must actually take photometry -- an
imager or a photometer -- and must not be retired; stating that
rule once keeps the refusal codes identical whichever subsystem
an operator touches first. Magnitudes accept decimal text or
exact integer milli-magnitudes, the house exact-unit shape: both
spellings at once is ambiguous and refused, a value finer than a
milli-magnitude is refused rather than rounded.

The median here is exact: an even count averages the two middle
values as a :class:`~fractions.Fraction` and rounds half-even to
whole milli-magnitudes only at the reporting boundary, so a
zero-point is never a float that drifted. Percentiles are exact
order statistics (nearest-rank), not interpolated estimates --
with the small samples a night produces, interpolation would
invent precision between two measured points.
"""

from __future__ import annotations

from datetime import timedelta
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_photometry as vp
from astrovault.errors import state
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date

PHOTOMETRY_INSTRUMENT_KINDS = ("imager", "photometer")


def require_photometry_instrument(store: Store, instrument_code: str, takes: str) -> Row:
    """Fetch an instrument and refuse non-photometry kinds and retired ones."""
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["kind"] not in PHOTOMETRY_INSTRUMENT_KINDS:
        raise state(
            "instrument_not_photometry",
            f"instrument {instrument_code} is a {instrument['kind']}, "
            f"not an imager or photometer; it takes no {takes}",
        )
    if instrument["status"] == "retired":
        raise state(
            "instrument_retired",
            f"instrument {instrument_code} is retired; it takes no {takes}",
        )
    return instrument


def parse_magnitude(
    magnitude: str | int | None,
    magnitude_milli: int | None,
    field: str = "magnitude",
) -> int:
    """One magnitude as decimal text or integer milli-magnitudes."""
    return vn.parse_exact_bounded(
        magnitude,
        magnitude_milli,
        vn.parse_decimal_milli,
        field,
        minimum=vp.MIN_MAGNITUDE_MILLI,
        maximum=vp.MAX_MAGNITUDE_MILLI,
    )


def parse_uncertainty(
    uncertainty: str | int | None,
    uncertainty_milli: int | None,
    field: str = "uncertainty",
) -> int:
    """One positive uncertainty as decimal text or milli-magnitudes."""
    return vn.parse_exact_bounded(
        uncertainty,
        uncertainty_milli,
        vn.parse_decimal_milli,
        field,
        minimum=vp.MIN_UNCERTAINTY_MILLI,
        maximum=vp.MAX_UNCERTAINTY_MILLI,
    )


def optional_uncertainty(
    uncertainty: str | int | None, uncertainty_milli: int | None
) -> int | None:
    """An optional uncertainty; neither spelling means not given."""
    if uncertainty is None and uncertainty_milli is None:
        return None
    return parse_uncertainty(uncertainty, uncertainty_milli)


def parse_airmass(airmass: str | int | None, airmass_milli: int | None) -> int | None:
    """An optional airmass as decimal text or integer milli-units."""
    if airmass is None and airmass_milli is None:
        return None
    return vn.parse_exact_bounded(
        airmass,
        airmass_milli,
        vn.parse_decimal_milli,
        "airmass",
        minimum=vp.MIN_AIRMASS_MILLI,
        maximum=vp.MAX_AIRMASS_MILLI,
    )


def require_filter(filter_name: str | None) -> str:
    """One declared photometry filter, exact spelling."""
    return vt.require_choice(filter_name, vp.PHOTOMETRY_FILTERS, "filter")


def optional_filter(filter_name: str | None) -> str | None:
    """An optional filter filter; absent stays absent."""
    return vt.optional_choice(filter_name, vp.PHOTOMETRY_FILTERS, "filter")


def median_fraction(values: list[int]) -> Fraction:
    """Exact median of integer milli-units as a Fraction."""
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return Fraction(ordered[middle])
    return Fraction(ordered[middle - 1] + ordered[middle], 2)


def median_milli(values: list[int]) -> int:
    """Exact median rounded half-even to whole milli-units."""
    return vn.round_half_even_fraction(median_fraction(values))


def percentile_milli(values: list[int], percent: int) -> int:
    """Nearest-rank percentile: an actual measured value, exact.

    Rank is ``ceil(percent / 100 * n)`` clamped into the sample,
    so p5 of twenty points is the smallest and p95 the
    nineteenth -- order statistics an operator can point at.
    """
    ordered = sorted(values)
    rank = -(-percent * len(ordered) // 100)
    return ordered[max(1, min(rank, len(ordered))) - 1]


def night_window(night: str) -> tuple[str, str]:
    """[start, end) stored-text bounds for one UTC calendar night date."""
    day = parse_date(night, "night")
    start = f"{day.isoformat()}T00:00:00Z"
    end = f"{(day + timedelta(days=1)).isoformat()}T00:00:00Z"
    return start, end
