"""Shared astrometry scenario: imagers, a spectrograph, sky targets.

``cam-1`` is the working imager, ``phot-1`` a photometer and
``spec-1`` a spectrograph (both refused for positions), and
``old-cam`` a retired imager. Targets: ``pm-1`` the proper-motion
subject at RA 150, Dec -30; ``ref-1`` a near neighbour;
``wrap-1``/``wrap-2`` straddling RA 0h; ``pole-1`` near the
north pole; ``gal-1`` near the galactic centre.
"""

from __future__ import annotations

from typing import Any

from astrovault import astrometric_solutions, instruments, position_measurements, targets
from astrovault.store import Store
from tests.conftest import ACTOR

TARGETS = (
    ("pm-1", "Proper Motion One", 150.0, -30.0),
    ("ref-1", "Reference One", 150.01, -29.99),
    ("wrap-1", "Wrap West", 359.99, 0.0),
    ("wrap-2", "Wrap East", 0.01, 0.0),
    ("pole-1", "Polar One", 10.0, 89.95),
    ("gal-1", "Galactic Centre Field", 266.405, -28.936),
)


def seed_astrometry(store: Store) -> None:
    instruments.create_instrument(
        store, actor=ACTOR, code="cam-1", name="Camera One", kind="imager"
    )
    instruments.create_instrument(
        store, actor=ACTOR, code="phot-1", name="Photometer One", kind="photometer"
    )
    instruments.create_instrument(
        store, actor=ACTOR, code="spec-1", name="Spectrograph One", kind="spectrograph"
    )
    instruments.create_instrument(
        store, actor=ACTOR, code="old-cam", name="Old Camera", kind="imager"
    )
    instruments.set_instrument_status(store, actor=ACTOR, code="old-cam", status="retired")
    for code, name, ra, dec in TARGETS:
        targets.create_target(
            store,
            actor=ACTOR,
            code=code,
            name=name,
            object_type="star",
            ra_deg=ra,
            dec_deg=dec,
            magnitude=11.0,
            catalogue="field-a" if code in ("pm-1", "ref-1") else "field-b",
        )


def make_solution(store: Store, code: str = "sol-1", **overrides: Any) -> dict[str, Any]:
    """A draft solution centred on pm-1: 0.25 arcsec/px, 4096 square."""
    values: dict[str, Any] = {
        "reference_catalogue": "Gaia DR3",
        "centre_ra_deg": "150",
        "centre_dec_deg": "-30",
        "reference_pixel_x": "2048.5",
        "reference_pixel_y": "2048.5",
        "plate_scale": "0.25",
        "rotation": "0",
        "rms": "0.05",
        "matched_stars": 120,
        "image_width_pixels": 4096,
        "image_height_pixels": 4096,
    }
    values.update(overrides)
    return astrometric_solutions.create_solution(store, actor=ACTOR, code=code, **values)


def make_measurement(store: Store, **overrides: Any) -> dict[str, Any]:
    """One good centroid measurement of pm-1 at epoch 2020.0, at nominal."""
    values: dict[str, Any] = {
        "target_code": "pm-1",
        "epoch": "2020.0",
        "ra_offset": "0",
        "dec_offset": "0",
        "uncertainty": "0.01",
        "instrument_code": "cam-1",
        "method": "centroid",
    }
    values.update(overrides)
    return position_measurements.record_measurement(store, actor=ACTOR, **values)
