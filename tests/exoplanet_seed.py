"""Shared exoplanet scenario: a southern site and a transiting candidate.

The target (RA 148, Dec -30) culminates over Cerro Alto near
04:00 UTC on 2027-03-01, in astronomical darkness; the candidate's
epoch is that instant (JD 2461465.666667) with a 2.5-day period, so
centres alternate between night (04:00 UTC) and day (16:00 UTC).

Everything downstream derives from this geometry, so it is
worth stating once: Cerro Alto at latitude -30.2, longitude
-70.7; a magnitude-10 star at RA 148, Dec -30, transiting
near the zenith around 04:00 UTC on 2027-03-01 with the Sun
more than 49 degrees below the horizon; an imager and a
spectrograph; one investigator as observer of record. The
candidate hd1-b has period 2.5 days, duration 180 minutes,
depth 10000 ppm, and epoch at that culmination, so even
cycles are textbook observable windows and odd cycles are
daylight below the horizon. Tests that need a different
geometry say so explicitly — a northern target that never
rises, a faint target with no magnitude, a short-period
candidate that floods the scan cap — rather than quietly
depending on a second scenario. The ``candidate_store``
fixture caches this seed as a template database, following
the house pattern, because rebuilding it per test would cost
more fsync time than the assertions it supports.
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


def observable_window(store: Store, code: str = "hd1-b", **overrides: Any) -> dict[str, Any]:
    """Observable transits at Cerro Alto over the seeded March window."""
    from astrovault import transit_observability

    values: dict[str, Any] = {
        "site_code": "cerro-alto",
        "from_date": "2027-03-01",
        "to_date": "2027-03-11",
    }
    values.update(overrides)
    return transit_observability.observable_transits(store, code, **values)


def priority_report(store: Store, **overrides: Any) -> dict[str, Any]:
    """Follow-up priority at Cerro Alto with the imaging camera."""
    from astrovault import exoplanet_priority

    values: dict[str, Any] = {
        "site_code": "cerro-alto",
        "instrument_code": "cam-1",
        "from_date": "2027-03-01",
    }
    values.update(overrides)
    return exoplanet_priority.followup_priority(store, **values)


def periodogram_report(store: Store, **overrides: Any) -> dict[str, Any]:
    """Lomb-Scargle over hd1 velocities, 1-30 day period range."""
    from astrovault import rv_periodogram

    values: dict[str, Any] = {
        "target_code": "hd1",
        "min_period_days": "1",
        "max_period_days": "30",
    }
    values.update(overrides)
    return rv_periodogram.periodogram(store, **values)


def bulk_velocities(
    store: Store,
    samples: list[tuple[str, int]],
    *,
    candidate_code: str | None = None,
) -> None:
    """Insert (instant, milli-m/s) velocities for hd1/spec-1 in one transaction.

    Periodogram tests need dozens of velocities; recording each
    through the domain would spend the suite's time on fsyncs
    rather than assertions. The recording path has its own
    tests, so bulk rows here are fixtures, not shortcuts around
    validation anyone is claiming to exercise.
    """
    stamp = "2027-01-01T00:00:00Z"
    rows = [
        ("hd1", candidate_code, at, velocity, 1500, "spec-1", stamp, stamp)
        for at, velocity in samples
    ]
    with store.transaction():
        store.conn.executemany(
            "INSERT INTO rv_observations (target_code, candidate_code, observed_at,"
            " velocity_milli_m_s, uncertainty_milli_m_s, instrument_code,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
