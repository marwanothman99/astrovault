"""Pointing test observations: commanded vs measured alt-az.

Angles are exact integer micro-degrees, entered as decimal degrees.
The residual is the great-circle separation between commanded and
measured positions in milli-arcseconds (azimuth plays the
right-ascension role, altitude the declination role in the astronomy
engine's stable atan2 form), converted at exactly 3,600,000
milli-arcseconds per degree and rounded half-even. Observations may
be recorded against draft or active models — a draft is tested before
activation — but never a superseded one.
"""

from __future__ import annotations

import math

from astrovault import registry_common as rc
from astrovault.astro import angular_separation_degrees
from astrovault.errors import refuse, state
from astrovault.pointing import microdeg_value
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
)
from astrovault.validation_numbers import (
    format_micro,
    format_milli,
)
from astrovault.validation_text import (
    optional_code,
    require_actor_code,
)


def enrich_observation(row: Row) -> Row:
    row["residual_arcsec"] = format_milli(int(row["residual_milli_arcsec"]))
    for field in ("commanded_alt", "commanded_az", "measured_alt", "measured_az"):
        row[f"{field}_deg"] = format_micro(int(row[f"{field}_microdeg"]))
    return row


def corrected_pointing(model: Row, *, altitude_microdeg: int, azimuth_microdeg: int) -> Row:
    """Apply a model's terms to a commanded alt-az (planning-grade).

    Altitude correction: altitude offset plus flexure
    ``sin_coeff * sin(alt) + cos_coeff * cos(alt)``. Azimuth
    correction: azimuth offset plus collimation. Results are integer
    micro-degrees rounded half-even; azimuth wraps into [0, 360).
    """
    alt_rad = math.radians(altitude_microdeg / 1_000_000)
    alt_correction = (
        int(model["altitude_offset_microdeg"])
        + int(model["flexure_sin_microdeg"]) * math.sin(alt_rad)
        + int(model["flexure_cos_microdeg"]) * math.cos(alt_rad)
    )
    az_correction = int(model["azimuth_offset_microdeg"]) + int(model["collimation_microdeg"])
    corrected_alt = altitude_microdeg + round(alt_correction)
    corrected_az = (azimuth_microdeg + az_correction) % 360_000_000
    return {
        "commanded_alt_microdeg": altitude_microdeg,
        "commanded_az_microdeg": azimuth_microdeg,
        "corrected_alt_microdeg": corrected_alt,
        "corrected_az_microdeg": corrected_az,
        "corrected_alt_deg": format_micro(corrected_alt),
        "corrected_az_deg": format_micro(corrected_az),
    }


def residual_milli_arcsec(
    commanded_alt_microdeg: int,
    commanded_az_microdeg: int,
    measured_alt_microdeg: int,
    measured_az_microdeg: int,
) -> int:
    """Great-circle separation commanded->measured, milli-arcseconds.

    Degrees convert at exactly 3,600,000 milli-arcseconds per degree,
    rounded half-even (Python's round on the float product).
    """
    separation_deg = angular_separation_degrees(
        commanded_az_microdeg / 1_000_000,
        commanded_alt_microdeg / 1_000_000,
        measured_az_microdeg / 1_000_000,
        measured_alt_microdeg / 1_000_000,
    )
    return round(separation_deg * 3_600_000)


def _angle(text: str | int | None, exact: int | None, field: str, maximum: int) -> int:
    value = microdeg_value(text, exact, field, maximum)
    if value < 0:
        raise refuse("out_of_range", f"{field} must be at least 0 degrees")
    return value


def record_observation(
    store: Store,
    *,
    actor: str,
    model_code: str,
    recorded_at: str,
    commanded_alt: str | int | None = None,
    commanded_az: str | int | None = None,
    measured_alt: str | int | None = None,
    measured_az: str | int | None = None,
    commanded_alt_microdeg: int | None = None,
    commanded_az_microdeg: int | None = None,
    measured_alt_microdeg: int | None = None,
    measured_az_microdeg: int | None = None,
    target_code: str | None = None,
) -> Row:
    actor, model_code = require_actor_code(actor, model_code, "model_code")
    recorded = format_datetime(parse_datetime(recorded_at, "recorded_at"))
    angles = {
        "commanded_alt": _angle(commanded_alt, commanded_alt_microdeg, "commanded_alt", 90_000_000),
        "commanded_az": _angle(commanded_az, commanded_az_microdeg, "commanded_az", 359_999_999),
        "measured_alt": _angle(measured_alt, measured_alt_microdeg, "measured_alt", 90_000_000),
        "measured_az": _angle(measured_az, measured_az_microdeg, "measured_az", 359_999_999),
    }
    target = optional_code(target_code, "target_code")
    with store.transaction():
        model = store.fetch("pointing_models", model_code, "pointing_model")
        if model["status"] == "superseded":
            raise state(
                "pointing_model_superseded",
                f"pointing model {model_code} is superseded; it takes no observations",
            )
        if target is not None:
            store.fetch("targets", target, "target")
        residual = residual_milli_arcsec(
            angles["commanded_alt"],
            angles["commanded_az"],
            angles["measured_alt"],
            angles["measured_az"],
        )
        observation_id = rc.insert_row(
            store,
            "pointing_observations",
            {
                "model_code": model_code,
                "target_code": target,
                "recorded_at": recorded,
                **{f"{field}_microdeg": value for field, value in angles.items()},
                "residual_milli_arcsec": residual,
            },
            stamp_updated=False,
        )
        store.audit(
            actor,
            "pointing_model.observe",
            "pointing_observation",
            str(observation_id),
            model=model_code,
            residual_milli_arcsec=residual,
        )
        row = store.query_one("SELECT * FROM pointing_observations WHERE id = ?", (observation_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return enrich_observation(row)


list_observations = child_lister(
    "pointing_observations",
    "recorded_at, id",
    (("model_code", None), ("target_code", None)),
    parent=("model_code", "pointing_models", "pointing_model"),
    enrich=enrich_observation,
)
