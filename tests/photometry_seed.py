"""Shared photometry scenario: imagers, a spectrograph, star targets.

``cam-1`` is the working imager, ``phot-1`` a photometer (also
admitted), ``spec-1`` a spectrograph every photometry creator
must refuse, and ``old-cam`` a retired imager. Targets are the
variable ``var-1``, comparison stars ``comp-1``/``comp-2``, and
the standard-star target ``std-1``.
"""

from __future__ import annotations

from typing import Any

from astrovault import instruments, photometry_points, targets
from astrovault.store import Store
from tests.conftest import ACTOR


def seed_photometry(store: Store) -> None:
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
    for code, name, ra in (
        ("var-1", "Variable One", 150.0),
        ("comp-1", "Comparison One", 150.1),
        ("comp-2", "Comparison Two", 150.2),
        ("std-1", "Standard One", 151.0),
        ("std-2", "Standard Two", 152.0),
    ):
        targets.create_target(
            store,
            actor=ACTOR,
            code=code,
            name=name,
            object_type="star",
            ra_deg=ra,
            dec_deg=-30.0,
            magnitude=10.0,
        )


def make_point(store: Store, **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "target_code": "var-1",
        "observed_at": "2027-03-01T01:00:00Z",
        "filter_name": "V",
        "magnitude": "12.500",
        "uncertainty": "0.020",
        "instrument_code": "cam-1",
    }
    values.update(overrides)
    return photometry_points.record_point(store, actor=ACTOR, **values)
