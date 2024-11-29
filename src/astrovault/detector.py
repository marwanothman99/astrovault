"""Detector characterisation: measured performance, acceptance, drift.

One record per lab/bench measurement of an instrument's detector:
gain and read noise in milli-electrons (per ADU / rms), dark current
in micro-electrons per second, full well in electrons, linearity
deviation and bad-pixel fraction in basis points. Records start
``draft``; acceptance evaluates declared criteria (defaults in
``declarations``, overridable per call) and only a passing draft may
be accepted. The drift report compares a record against the previous
accepted characterisation of the same instrument, metric by metric in
basis points, exact round-half-even integer arithmetic.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    DETECTOR_MAX_BAD_PIXEL_BPS,
    DETECTOR_MAX_DARK_CURRENT_MICRO,
    DETECTOR_MAX_LINEARITY_BPS,
    DETECTOR_MAX_READ_NOISE_MILLI,
    DETECTOR_MIN_FULL_WELL_ELECTRONS,
    DETECTOR_STATUSES,
)
from astrovault.errors import refuse, state
from astrovault.registry_shapes import getter, insert_audited, lister
from astrovault.store import Row, Store


@dataclass(frozen=True)
class AcceptanceCriteria:
    """Detector acceptance thresholds; defaults are the declared policy."""

    max_read_noise_milli: int = DETECTOR_MAX_READ_NOISE_MILLI
    max_dark_current_micro: int = DETECTOR_MAX_DARK_CURRENT_MICRO
    max_linearity_bps: int = DETECTOR_MAX_LINEARITY_BPS
    max_bad_pixel_bps: int = DETECTOR_MAX_BAD_PIXEL_BPS
    min_full_well_electrons: int = DETECTOR_MIN_FULL_WELL_ELECTRONS

    def validate(self) -> AcceptanceCriteria:
        v.require_int(self.max_read_noise_milli, "max_read_noise_milli", minimum=0, maximum=10**9)
        v.require_int(
            self.max_dark_current_micro, "max_dark_current_micro", minimum=0, maximum=10**12
        )
        v.require_int(self.max_linearity_bps, "max_linearity_bps", minimum=0, maximum=10_000)
        v.require_int(self.max_bad_pixel_bps, "max_bad_pixel_bps", minimum=0, maximum=10_000)
        v.require_int(
            self.min_full_well_electrons, "min_full_well_electrons", minimum=0, maximum=10**12
        )
        return self


def bad_pixel_bps(row: Row) -> int | None:
    """Bad pixels as basis points of the array, when its size is known."""
    total = row["total_pixel_count"]
    if total is None:
        return None
    return v.round_half_even_div(int(row["bad_pixel_count"]) * 10_000, int(total))


def enrich_detector(row: Row) -> Row:
    row["gain"] = v.format_milli(int(row["gain_milli"]))
    row["read_noise"] = v.format_milli(int(row["read_noise_milli"]))
    row["dark_current"] = v.format_micro(int(row["dark_current_micro"]))
    row["bad_pixel_bps"] = bad_pixel_bps(row)
    return row


def _exact(
    text: str | int | None,
    exact: int | None,
    parser: Callable[[str | int | None, str], int],
    field: str,
    minimum: int,
    maximum: int,
) -> int:
    return v.parse_exact_bounded(
        text,
        exact,
        parser,
        field,
        minimum=minimum,
        maximum=maximum,
    )


def create_characterisation(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    measured_on: str,
    gain: str | int | None = None,
    gain_milli: int | None = None,
    read_noise: str | int | None = None,
    read_noise_milli: int | None = None,
    dark_current: str | int | None = None,
    dark_current_micro: int | None = None,
    full_well_electrons: int,
    linearity_deviation_bps: int,
    bad_pixel_count: int,
    total_pixel_count: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    instrument_code = v.require_code(instrument_code, "instrument_code")
    bad = v.require_int(bad_pixel_count, "bad_pixel_count", minimum=0, maximum=10**12)
    total = v.optional_int(total_pixel_count, "total_pixel_count", minimum=1, maximum=10**12)
    if total is not None and bad > total:
        raise refuse(
            "bad_pixels_exceed_total",
            f"bad_pixel_count {bad} exceeds total_pixel_count {total}",
        )
    values = rc.coded_values(
        code,
        "draft",
        instrument_code=instrument_code,
        measured_on=v.parse_date(measured_on, "measured_on").isoformat(),
        gain_milli=_exact(gain, gain_milli, v.parse_decimal_milli, "gain", 1, 1_000_000),
        read_noise_milli=_exact(
            read_noise, read_noise_milli, v.parse_decimal_milli, "read_noise", 0, 1_000_000
        ),
        dark_current_micro=_exact(
            dark_current, dark_current_micro, v.parse_decimal_micro, "dark_current", 0, 10**9
        ),
        full_well_electrons=v.require_int(
            full_well_electrons, "full_well_electrons", minimum=1, maximum=10**9
        ),
        linearity_deviation_bps=v.require_int(
            linearity_deviation_bps, "linearity_deviation_bps", minimum=0, maximum=10_000
        ),
        bad_pixel_count=bad,
        total_pixel_count=total,
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "detector_characterisations", code, "detector_characterisation")
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["status"] == "retired":
            raise state(
                "instrument_retired",
                f"instrument {instrument_code} is retired; it takes no characterisations",
            )
        return insert_audited(
            store,
            "detector_characterisations",
            "detector_characterisation",
            values,
            actor,
            instrument=instrument_code,
            measured_on=values["measured_on"],
            enrich=enrich_detector,
        )


get_characterisation = getter(
    "detector_characterisations", "detector_characterisation", enrich_detector
)

list_characterisations = lister(
    "detector_characterisations",
    DETECTOR_STATUSES,
    ("code", "notes"),
    filters=(("instrument_code", None),),
    enrich=enrich_detector,
)
