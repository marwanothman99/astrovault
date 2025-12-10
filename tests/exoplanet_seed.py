"""Shared exoplanet scenario: a southern site and a transiting candidate.

The target (RA 148, Dec -30) culminates over Cerro Alto near
04:00 UTC on 2027-03-01, in astronomical darkness; the candidate's
epoch is that instant (JD 2461465.666667) with a 2.5-day period, so
centres alternate between night (04:00 UTC) and day (16:00 UTC).
"""

from __future__ import annotations

from typing import Any

from astrovault import exoplanet_candidates, instruments, people, sites, targets
from astrovault.store import Store
from tests.conftest import ACTOR

EPOCH_DAYS = "2461465.666667"
EPOCH_MICRO = 2_461_465_666_667


def seed_network(store: Store) -> None:
    sites.create_site(
        store,
        actor=ACTOR,
        code="cerro-alto",
        name="Cerro Alto",
        latitude_deg=-30.2,
        longitude_deg=-70.7,
        elevation_m=2200.0,
    )
    people.create_institution(store, actor=ACTOR, code="astro-inst", name="Institute")
    people.create_investigator(
        store,
        actor=ACTOR,
        code="pi-1",
        institution_code="astro-inst",
        full_name="Pat Investigator",
        email="pi-1@example.org",
        role="observer",
    )
    targets.create_target(
        store,
        actor=ACTOR,
        code="hd1",
        name="HD 1",
        object_type="star",
        ra_deg=148.0,
        dec_deg=-30.0,
        magnitude=10.0,
    )
    instruments.create_instrument(store, actor=ACTOR, code="cam-1", name="Camera", kind="imager")
    instruments.create_instrument(
        store, actor=ACTOR, code="spec-1", name="Spectrograph", kind="spectrograph"
    )


def make_candidate(store: Store, code: str = "hd1-b", **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "code": code,
        "target_code": "hd1",
        "name": "HD 1 b",
        "period_days": "2.5",
        "epoch_days": EPOCH_DAYS,
        "duration_minutes": 180,
        "depth_ppm": 10_000,
    }
    values.update(overrides)
    return exoplanet_candidates.create_candidate(store, actor=ACTOR, **values)


def seed_candidate(store: Store, **overrides: Any) -> dict[str, Any]:
    seed_network(store)
    return make_candidate(store, **overrides)


def make_star(store: Store, code: str, **overrides: Any) -> dict[str, Any]:
    """One extra catalogue star for mismatch/never-above scenarios."""
    values: dict[str, Any] = {
        "code": code,
        "name": code.replace("-", " ").title(),
        "object_type": "star",
        "ra_deg": 148.0,
        "dec_deg": -30.0,
        "magnitude": 11.0,
    }
    values.update(overrides)
    return targets.create_target(store, actor=ACTOR, **values)
