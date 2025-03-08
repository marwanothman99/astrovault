"""Detector acceptance evaluation, drift, and SNR from a record.

Acceptance checks a characterisation against declared criteria
(defaults in ``declarations_engineering``, overridable per call); the bad-pixel
check is unknown — not failed — when the array size was not recorded.
Drift compares against the previous accepted characterisation of the
same instrument in exact basis points. The SNR wrapper feeds the
record's measured read noise and dark current into the pure exposure
calculator and flags full-well saturation.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.detector import (
    AcceptanceCriteria,
    bad_pixel_bps,
    enrich_detector,
    get_characterisation,
)
from astrovault.detector_snr import exposure_snr
from astrovault.errors import state
from astrovault.store import Row, Store
from astrovault.validation_numbers import (
    parse_decimal_milli,
    parse_seconds_to_milliseconds,
    round_half_even_div,
)
from astrovault.validation_text import require_actor_code

_METRICS = (
    "gain_milli",
    "read_noise_milli",
    "dark_current_micro",
    "full_well_electrons",
    "linearity_deviation_bps",
    "bad_pixel_count",
)


def evaluate_characterisation(
    store: Store, code: str, criteria: AcceptanceCriteria | None = None
) -> dict[str, object]:
    """Check one record against acceptance criteria, check by check.

    The bad-pixel check is ``unknown`` (not failed) when the array
    size was not recorded; every other check is pass/fail.
    """
    criteria = (criteria or AcceptanceCriteria()).validate()
    row = get_characterisation(store, code)
    checks: list[dict[str, object]] = []

    def check(name: str, value: int | None, threshold: int, passed: bool | None) -> None:
        checks.append({"name": name, "value": value, "threshold": threshold, "passed": passed})

    check(
        "read_noise_milli",
        int(row["read_noise_milli"]),
        criteria.max_read_noise_milli,
        int(row["read_noise_milli"]) <= criteria.max_read_noise_milli,
    )
    check(
        "dark_current_micro",
        int(row["dark_current_micro"]),
        criteria.max_dark_current_micro,
        int(row["dark_current_micro"]) <= criteria.max_dark_current_micro,
    )
    check(
        "linearity_deviation_bps",
        int(row["linearity_deviation_bps"]),
        criteria.max_linearity_bps,
        int(row["linearity_deviation_bps"]) <= criteria.max_linearity_bps,
    )
    bps = bad_pixel_bps(row)
    check(
        "bad_pixel_bps",
        bps,
        criteria.max_bad_pixel_bps,
        None if bps is None else bps <= criteria.max_bad_pixel_bps,
    )
    check(
        "full_well_electrons",
        int(row["full_well_electrons"]),
        criteria.min_full_well_electrons,
        int(row["full_well_electrons"]) >= criteria.min_full_well_electrons,
    )
    return {
        "code": row["code"],
        "instrument_code": row["instrument_code"],
        "status": row["status"],
        "checks": checks,
        "passed": all(item["passed"] is not False for item in checks),
        "failed_checks": [item["name"] for item in checks if item["passed"] is False],
        "unknown_checks": [item["name"] for item in checks if item["passed"] is None],
    }


def accept_characterisation(
    store: Store, *, actor: str, code: str, criteria: AcceptanceCriteria | None = None
) -> Row:
    """Accept a draft that passes the criteria; refuse one that fails."""
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("detector_characterisations", code, "detector_characterisation")
        if row["status"] == "accepted":
            raise state("detector_already_accepted", f"characterisation {code} is already accepted")
        evaluation = evaluate_characterisation(store, code, criteria)
        if not evaluation["passed"]:
            failed_checks = evaluation["failed_checks"]
            assert isinstance(failed_checks, list)  # noqa: S101 - built above
            failed = ", ".join(str(name) for name in failed_checks)
            raise state(
                "detector_acceptance_failed",
                f"characterisation {code} fails acceptance criteria: {failed}",
            )
        rc.update_row(store, "detector_characterisations", code, status="accepted")
        store.audit_action(
            actor,
            "detector_characterisation.accept",
            code,
            instrument=row["instrument_code"],
            unknown_checks=evaluation["unknown_checks"],
        )
        result = enrich_detector(
            store.fetch("detector_characterisations", code, "detector_characterisation")
        )
        result["evaluation"] = evaluation
        return result


def _drift_bps(previous: int, current: int) -> int | None:
    if previous == 0:
        return 0 if current == 0 else None
    return round_half_even_div((current - previous) * 10_000, previous)


def drift_report(store: Store, code: str) -> dict[str, object]:
    """Metric drift vs the previous accepted characterisation, in bps."""
    row = get_characterisation(store, code)
    previous = store.query_one(
        "SELECT * FROM detector_characterisations "
        "WHERE instrument_code = ? AND status = 'accepted' AND code != ? "
        "AND (measured_on < ? OR (measured_on = ? AND created_at < ?)) "
        "ORDER BY measured_on DESC, created_at DESC, code DESC LIMIT 1",
        (
            row["instrument_code"],
            code,
            row["measured_on"],
            row["measured_on"],
            row["created_at"],
        ),
    )
    if previous is None:
        return {
            "code": code,
            "instrument_code": row["instrument_code"],
            "previous_code": None,
            "metrics": {},
        }
    return {
        "code": code,
        "instrument_code": row["instrument_code"],
        "previous_code": previous["code"],
        "previous_measured_on": previous["measured_on"],
        "measured_on": row["measured_on"],
        "metrics": {
            metric: {
                "previous": int(previous[metric]),
                "current": int(row[metric]),
                "delta": int(row[metric]) - int(previous[metric]),
                "drift_bps": _drift_bps(int(previous[metric]), int(row[metric])),
            }
            for metric in _METRICS
        },
    }


def snr_for_characterisation(
    store: Store,
    *,
    code: str,
    magnitude: str | int,
    exposure_seconds: str | int,
    throughput_bps: int = 5000,
    reference_flux_e_per_s: int | None = None,
    sky_e_per_s_per_pixel: str | int = "0",
    aperture_pixels: int = 1,
) -> dict[str, object]:
    """Exposure SNR using this detector's read noise and dark current.

    Also reports whether the mean signal per aperture pixel would
    saturate the measured full well.
    """
    row = get_characterisation(store, code)
    kwargs: dict[str, object] = {
        "magnitude_milli": parse_decimal_milli(magnitude, "magnitude"),
        "exposure_milliseconds": parse_seconds_to_milliseconds(
            exposure_seconds, "exposure_seconds"
        ),
        "throughput_bps": throughput_bps,
        "sky_milli_e_per_s_per_pixel": parse_decimal_milli(
            sky_e_per_s_per_pixel, "sky_e_per_s_per_pixel"
        ),
        "dark_micro_e_per_s_per_pixel": int(row["dark_current_micro"]),
        "read_noise_milli_e": int(row["read_noise_milli"]),
        "aperture_pixels": aperture_pixels,
    }
    if reference_flux_e_per_s is not None:
        kwargs["reference_flux_e_per_s"] = reference_flux_e_per_s
    result = exposure_snr(**kwargs)  # type: ignore[arg-type]
    result["code"] = code
    result["instrument_code"] = row["instrument_code"]
    result["full_well_electrons"] = int(row["full_well_electrons"])
    per_pixel = result["signal_milli_electrons_per_pixel"]
    assert isinstance(per_pixel, int)  # noqa: S101 - calculator contract
    result["saturated"] = per_pixel > int(row["full_well_electrons"]) * 1000
    return result
