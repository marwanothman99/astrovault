"""Minor planets and occultations: orbit maths, catalogue, reports, CLI.

Known-answer cases carry the weight: Kepler at e=0 and at a
hand-computed e=0.5 point, magnitude H + 5*log10(r*delta)
at r=2/delta=1, a chord whose length is exact integer
arithmetic, and a two-chord circle fit recovering the
radius the endpoints were built from.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from astrovault import minor_planet_ephemeris as ephemeris
from astrovault import minor_planet_orbits as orbits
from astrovault import minor_planets, occultations, sites, targets
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.occultation_chords import chord_fit
from astrovault.store import Store
from tests.conftest import (
    json_cmd,
    raises_code,
    run_cmd,
    store_at_latest,
    store_at_schema,
    table_names,
)

ELEMENTS: dict[str, Any] = {
    "semi_major_axis": "2.5",
    "eccentricity": "0.1",
    "inclination": "5",
    "node": "80",
    "perihelion": "40",
    "mean_anomaly": "10",
    "epoch": "2027",
    "h_magnitude": "14",
}


def make_planet(store: Store, code: str = "eros", **overrides: Any) -> dict[str, Any]:
    values = {**ELEMENTS, "designation": f"433 {code}", "name": code.title(), **overrides}
    return minor_planets.create_minor_planet(store, actor="ops", code=code, **values)


def make_cerro(store: Store) -> None:
    sites.create_site(
        store,
        actor="ops",
        code="cerro",
        name="Cerro",
        latitude_deg=-30.2,
        longitude_deg=-70.7,
        elevation_m=2200,
    )


def negative_report(store: Store, observer: str, offset: int) -> dict[str, Any]:
    return report(
        store,
        observer,
        outcome="negative",
        cross_track_offset_km=offset,
        disappearance_at=None,
        reappearance_at=None,
    )


def circle_chords(store: Store) -> None:
    """Two positive chords of the known 100 km circle."""
    report(store, "Ana")
    report(
        store,
        "Ben",
        cross_track_offset_km=30,
        disappearance_at="2027-02-28T23:59:56Z",
        reappearance_at="2027-03-01T00:00:04Z",
    )


def cli_ok(db: Path, command: str) -> None:
    assert run_cmd(db, command) == 0, command


def seed_event(store: Store, code: str = "occ-1", **overrides: Any) -> dict[str, Any]:
    if store.query_one("SELECT code FROM sites WHERE code = 'cerro'") is None:
        make_cerro(store)
        targets.create_target(
            store,
            actor="ops",
            code="star-1",
            name="Star",
            object_type="star",
            ra_deg=150.0,
            dec_deg=-30.0,
        )
        make_planet(store)
    values: dict[str, Any] = {
        "minor_planet_code": "eros",
        "target_code": "star-1",
        "predicted_at": "2027-03-01T00:00:00Z",
        "shadow_width_km": 100,
        "shadow_velocity": "10",
        "probability": "75",
        **overrides,
    }
    return occultations.create_occultation_event(store, actor="ops", code=code, **values)


def report(store: Store, observer: str, **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "event_code": "occ-1",
        "site_code": "cerro",
        "observer": observer,
        "outcome": "positive",
        "cross_track_offset_km": 0,
        "disappearance_at": "2027-02-28T23:59:55Z",
        "reappearance_at": "2027-03-01T00:00:05Z",
        **overrides,
    }
    return occultations.record_occultation_report(store, actor="ops", **values)


# -- pure orbit mathematics -------------------------------------------


def test_kepler_circular_and_known_eccentric_case() -> None:
    assert orbits.solve_kepler(math.radians(90.0), 0.0) == pytest.approx(math.radians(90.0))
    eccentric = orbits.solve_kepler(math.radians(90.0), 0.5)
    assert math.degrees(eccentric) == pytest.approx(115.7936209332, abs=1e-9)
    true_anomaly = 2.0 * math.atan2(
        math.sqrt(1.5) * math.sin(eccentric / 2.0), math.sqrt(0.5) * math.cos(eccentric / 2.0)
    )
    assert math.degrees(true_anomaly) == pytest.approx(140.1776126294, abs=1e-9)
    # Mean anomaly wraps: 450 degrees is the 90-degree case again.
    wrapped = orbits.solve_kepler(math.radians(450.0), 0.5)
    assert wrapped == pytest.approx(eccentric)


def test_kepler_refusals() -> None:
    for bad_e in (-0.1, 0.9, 1.5):
        with raises_code(ValidationError, "eccentricity_out_of_range"):
            orbits.solve_kepler(1.0, bad_e)
    with raises_code(ValidationError, "invalid_orbit"):
        orbits.solve_kepler(1.0, math.nan)
    with raises_code(ValidationError, "invalid_orbit"):
        orbits.solve_kepler(math.inf, 0.1)


def test_predicted_magnitude_hand_computed() -> None:
    # H=10, r=2, delta=1: 10 + 5*log10(2) = 11.5051499783.
    assert orbits.predicted_magnitude_milli(10_000, 2.0, 1.0) == 11_505
    assert orbits.predicted_magnitude_milli(10_000, 1.0, 1.0) == 10_000
    with raises_code(ValidationError, "invalid_orbit"):
        orbits.predicted_magnitude_milli(10_000, 0.0, 1.0)
    with raises_code(ValidationError, "invalid_orbit"):
        orbits.predicted_magnitude_milli(10_000, 1.0, -1.0)


def _elements(**overrides: Any) -> orbits.OrbitalElements:
    values: dict[str, Any] = {
        "a_milli_au": 2500,
        "e_micro": 0,
        "i_milli_deg": 0,
        "node_milli_deg": 0,
        "peri_milli_deg": 0,
        "mean_anomaly_milli_deg": 0,
        "epoch_micro_year": 2_027_000_000,
        "h_milli": 14_000,
        **overrides,
    }
    return orbits.OrbitalElements(**values)


def test_heliocentric_circular_orbit_at_epoch() -> None:
    elements = _elements()
    from datetime import timedelta

    moment = datetime(2000, 1, 1, 12, tzinfo=timezone.utc) + timedelta(days=27 * 365.25)
    position = orbits.heliocentric_position(elements, moment)
    assert position.distance_au == pytest.approx(2.5, abs=1e-9)
    assert position.x_au == pytest.approx(2.5, abs=1e-6)
    assert position.y_au == pytest.approx(0.0, abs=1e-6)
    assert position.z_au == 0.0
    assert position.true_anomaly_deg == pytest.approx(0.0, abs=1e-9)


def test_earth_position_is_unit_circle() -> None:
    moment = datetime(2027, 6, 1, tzinfo=timezone.utc)
    x, y, z = orbits.earth_heliocentric_ecliptic(moment)
    assert math.hypot(x, y, z) == pytest.approx(1.0, abs=1e-12)


def test_geocentric_position_ranges_and_motion() -> None:
    elements = _elements(e_micro=100_000, i_milli_deg=5000, mean_anomaly_milli_deg=40_000)
    position = orbits.geocentric_position(elements, datetime(2027, 3, 1, tzinfo=timezone.utc))
    assert 0.0 <= position.ra_deg < 360.0
    assert -90.0 <= position.dec_deg <= 90.0
    assert position.distance_au > 0.0
    assert 0.0 <= position.elongation_deg <= 180.0
    assert 0.0 <= position.phase_angle_deg <= 180.0
    assert position.motion_milli_arcsec_per_hour > 0


def test_alignment_search_finds_opposition_and_conjunction() -> None:
    elements = _elements()
    found = orbits.find_alignments(
        elements,
        datetime(2027, 1, 1, tzinfo=timezone.utc),
        datetime(2029, 6, 1, tzinfo=timezone.utc),
    )
    kinds = [entry["kind"] for entry in found]
    assert "opposition" in kinds
    assert "conjunction" in kinds
    for entry in found:
        if entry["kind"] == "opposition":
            assert int(entry["elongation_milli_deg"]) > 150_000  # type: ignore[arg-type]
        else:
            assert int(entry["elongation_milli_deg"]) < 30_000  # type: ignore[arg-type]
    assert (
        orbits.find_alignments(
            elements,
            datetime(2029, 1, 1, tzinfo=timezone.utc),
            datetime(2027, 1, 1, tzinfo=timezone.utc),
        )
        == []
    )


# -- catalogue ---------------------------------------------------------


def test_create_decimal_and_exact_spellings(store: Store) -> None:
    row = make_planet(store, status="numbered")
    assert row["a_milli_au"] == 2500
    assert row["e_micro"] == 100_000
    assert row["a_au"] == "2.5"
    assert row["eccentricity"] == "0.1"
    assert row["epoch"] == "2027"
    exact = minor_planets.create_minor_planet(
        store,
        actor="ops",
        code="exact-1",
        designation="2027 AB",
        a_milli_au=1458,
        e_micro=223_000,
        i_milli_deg=10_830,
        node_milli_deg=304_300,
        peri_milli_deg=178_900,
        mean_anomaly_milli_deg=20_000,
        epoch_micro_year=2_027_000_000,
        h_milli=11_160,
    )
    assert exact["status"] == "unnumbered"
    assert exact["h_magnitude"] == "11.16"
    rows, total = minor_planets.list_minor_planets(store)
    assert total == 2
    assert {row["code"] for row in rows} == {"eros", "exact-1"}


def test_create_refusals(store: Store) -> None:
    make_planet(store)
    with raises_code(ConflictError, "designation_exists"):
        make_planet(store, code="other", designation="433 eros")
    with raises_code(ConflictError, "minor_planet_exists"):
        make_planet(store, designation="999 Other")
    with raises_code(ValidationError, "out_of_range"):
        make_planet(store, code="e9", designation="e9", eccentricity="0.9")
    with raises_code(ValidationError, "out_of_range"):
        make_planet(store, code="tiny", designation="tiny", semi_major_axis="0.05")
    with raises_code(ValidationError, "fractional_milli"):
        make_planet(store, code="frac", designation="frac", semi_major_axis="1.2345")
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_planet(store, code="amb", designation="amb", e_micro=100_000)
    with raises_code(ValidationError, "blank_field"):
        make_planet(store, code="noepoch", designation="noepoch", epoch=None)
    with raises_code(NotFoundError, "minor_planet_not_found"):
        minor_planets.get_minor_planet(store, "ghost")


def test_status_lifecycle(store: Store) -> None:
    make_planet(store)
    row = minor_planets.set_minor_planet_status(store, actor="ops", code="eros", status="numbered")
    assert row["status"] == "numbered"
    with raises_code(StateError, "invalid_transition"):
        minor_planets.set_minor_planet_status(store, actor="ops", code="eros", status="unnumbered")
    minor_planets.set_minor_planet_status(store, actor="ops", code="eros", status="lost")
    row = minor_planets.set_minor_planet_status(
        store, actor="ops", code="eros", status="unnumbered"
    )
    assert row["status"] == "unnumbered"


def test_update_elements_as_set(store: Store) -> None:
    make_planet(store)
    make_planet(store, code="other", designation="999 Other")
    with raises_code(ValidationError, "blank_field"):
        minor_planets.update_minor_planet(store, actor="ops", code="eros", semi_major_axis="2.6")
    row = minor_planets.update_minor_planet(
        store, actor="ops", code="eros", **{**ELEMENTS, "semi_major_axis": "2.6"}
    )
    assert row["a_milli_au"] == 2600
    row = minor_planets.update_minor_planet(
        store, actor="ops", code="eros", name="Eros (recovered)", notes="recovered"
    )
    assert row["name"] == "Eros (recovered)"
    assert row["notes"] == "recovered"
    with raises_code(ConflictError, "designation_exists"):
        minor_planets.update_minor_planet(store, actor="ops", code="eros", designation="999 Other")
    with raises_code(ValidationError, "no_changes"):
        minor_planets.update_minor_planet(store, actor="ops", code="eros")
    actions = [row["action"] for row in store.query("SELECT action FROM audit_log ORDER BY id")]
    assert "minor_planet.create" in actions
    assert "minor_planet.update" in actions


# -- position and ephemeris -------------------------------------------


def test_position_payload_and_lost_warning(store: Store) -> None:
    make_planet(store)
    payload = ephemeris.minor_planet_position(store, code="eros", at="2027-03-01T00:00:00Z")
    assert payload["ok"] is True
    assert payload["warnings"] == []
    assert "Keplerian" in str(payload["accuracy"])
    assert int(payload["distance_milli_au"]) > 0  # type: ignore[arg-type]
    assert payload["ra_sexagesimal"]
    minor_planets.set_minor_planet_status(store, actor="ops", code="eros", status="lost")
    payload = ephemeris.minor_planet_position(store, code="eros", at="2027-03-01T00:00:00Z")
    assert payload["ok"] is False
    assert payload["warnings"] == ["lost_object"]


def test_position_with_site(store: Store) -> None:
    seed_event(store)
    payload = ephemeris.minor_planet_position(
        store, code="eros", at="2027-03-01T00:00:00Z", site_code="cerro"
    )
    site = payload["site"]
    assert isinstance(site, dict)
    assert site["site"] == "cerro"
    assert "altitude_deg" in site


def test_ephemeris_rows_alignments_and_site(store: Store) -> None:
    seed_event(store)
    payload = ephemeris.minor_planet_ephemeris(
        store, code="eros", from_date="2027-01-01", to_date="2027-12-31", step_days=30
    )
    assert payload["ok"] is True
    rows = payload["rows"]
    assert isinstance(rows, list) and len(rows) == 13
    assert rows[0]["date"] == "2027-01-01"
    assert payload["alignments"]
    sited = ephemeris.minor_planet_ephemeris(
        store,
        code="eros",
        from_date="2027-01-01",
        to_date="2027-03-31",
        step_days=7,
        site_code="cerro",
    )
    assert "observable_rows" in sited
    assert sited["min_altitude_deg"] == 20.0


def test_ephemeris_refusals_and_partial(store: Store) -> None:
    seed_event(store)
    with raises_code(ValidationError, "invalid_date_range"):
        ephemeris.minor_planet_ephemeris(
            store, code="eros", from_date="2027-02-01", to_date="2027-01-01"
        )
    with raises_code(ValidationError, "out_of_range"):
        ephemeris.minor_planet_ephemeris(
            store, code="eros", from_date="2027-01-01", to_date="2027-02-01", step_days=0
        )
    with raises_code(ValidationError, "ephemeris_span_too_long"):
        ephemeris.minor_planet_ephemeris(
            store, code="eros", from_date="2027-01-01", to_date="2040-01-01", step_days=366
        )
    with raises_code(ValidationError, "ephemeris_too_many_rows"):
        ephemeris.minor_planet_ephemeris(
            store, code="eros", from_date="2027-01-01", to_date="2030-01-01"
        )
    with raises_code(ValidationError, "out_of_range"):
        ephemeris.minor_planet_ephemeris(
            store,
            code="eros",
            from_date="2027-01-01",
            to_date="2027-01-31",
            site_code="cerro",
            min_altitude_deg="95",
        )
    minor_planets.set_minor_planet_status(store, actor="ops", code="eros", status="lost")
    payload = ephemeris.minor_planet_ephemeris(
        store, code="eros", from_date="2027-01-01", to_date="2027-01-31", step_days=7
    )
    assert payload["ok"] is False
    assert "lost_object" in payload["warnings"]  # type: ignore[operator]


def test_ephemeris_not_observable_from_site(store: Store) -> None:
    make_planet(store)
    sites.create_site(
        store,
        actor="ops",
        code="pole",
        name="Pole",
        latitude_deg=89.0,
        longitude_deg=0.0,
        elevation_m=10,
    )
    payload = ephemeris.minor_planet_ephemeris(
        store,
        code="eros",
        from_date="2027-06-01",
        to_date="2027-06-30",
        step_days=7,
        site_code="pole",
        min_altitude_deg="80",
    )
    assert payload["observable_rows"] == 0
    assert payload["ok"] is False
    assert "not_observable_from_site" in payload["warnings"]  # type: ignore[operator]


# -- occultations ------------------------------------------------------


def test_event_create_exact_spellings_and_list(store: Store) -> None:
    row = seed_event(store)
    assert row["probability_bps"] == 7500
    assert row["probability_percent"] == "75"
    assert row["shadow_velocity_km_s"] == "10"
    exact = seed_event(
        store,
        code="occ-2",
        shadow_velocity=None,
        shadow_velocity_milli_km_s=12_500,
        probability=None,
        probability_bps=3333,
    )
    assert exact["shadow_velocity_km_s"] == "12.5"
    rows, total = occultations.list_occultation_events(store, minor_planet_code="eros")
    assert total == 2 and len(rows) == 2
    rows, total = occultations.list_occultation_events(store, target_code="star-1")
    assert total == 2
    with raises_code(NotFoundError, "minor_planet_not_found"):
        occultations.list_occultation_events(store, minor_planet_code="ghost")
    with raises_code(NotFoundError, "target_not_found"):
        occultations.list_occultation_events(store, target_code="ghost")


def test_event_create_refusals(store: Store) -> None:
    seed_event(store)
    with raises_code(ValidationError, "datetime_not_second_aligned"):
        seed_event(store, code="occ-x", predicted_at="2027-03-01T00:00:00.500000Z")
    with raises_code(ValidationError, "fractional_bps"):
        seed_event(store, code="occ-x", probability="75.555")
    with raises_code(ValidationError, "out_of_range"):
        seed_event(store, code="occ-x", probability="101")
    with raises_code(ValidationError, "out_of_range"):
        seed_event(store, code="occ-x", shadow_width_km=0)
    with raises_code(NotFoundError, "minor_planet_not_found"):
        seed_event(store, code="occ-x", minor_planet_code="ghost")
    with raises_code(NotFoundError, "target_not_found"):
        seed_event(store, code="occ-x", target_code="ghost")


def test_event_update_and_status(store: Store) -> None:
    seed_event(store)
    row = occultations.update_occultation_event(
        store, actor="ops", code="occ-1", probability="80", shadow_width_km=110
    )
    assert row["probability_bps"] == 8000
    assert row["shadow_width_km"] == 110
    occultations.set_occultation_status(store, actor="ops", code="occ-1", status="cancelled")
    with raises_code(StateError, "event_not_predicted"):
        occultations.update_occultation_event(store, actor="ops", code="occ-1", probability="10")
    row = occultations.update_occultation_event(
        store, actor="ops", code="occ-1", notes="clouded out"
    )
    assert row["notes"] == "clouded out"
    occultations.set_occultation_status(store, actor="ops", code="occ-1", status="predicted")
    with raises_code(ValidationError, "no_changes"):
        occultations.update_occultation_event(store, actor="ops", code="occ-1")


def test_positive_report_exact_chord_and_observed_flip(store: Store) -> None:
    seed_event(store)
    row = report(store, "Ana")
    assert row["duration_seconds"] == 10
    assert row["chord_length_milli_km"] == 100_000
    assert row["chord_length_km"] == "100"
    assert occultations.get_occultation_event(store, "occ-1")["status"] == "observed"
    fetched = occultations.get_occultation_report(store, int(row["id"]))
    assert fetched["observer"] == "Ana"
    with raises_code(ConflictError, "occultation_report_exists"):
        report(store, "Ana")
    with raises_code(StateError, "invalid_transition"):
        occultations.set_occultation_status(store, actor="ops", code="occ-1", status="predicted")


def test_negative_report_and_listing(store: Store) -> None:
    seed_event(store)
    row = negative_report(store, "Cid", 80)
    assert row["duration_seconds"] is None
    assert row["chord_length_km"] is None
    assert occultations.get_occultation_event(store, "occ-1")["status"] == "predicted"
    report(store, "Ana")
    rows, total = occultations.list_occultation_reports(store, event_code="occ-1")
    assert total == 2
    rows, total = occultations.list_occultation_reports(
        store, event_code="occ-1", outcome="negative"
    )
    assert total == 1 and rows[0]["observer"] == "Cid"
    updated = occultations.update_occultation_report(
        store, actor="ops", report_id=int(row["id"]), notes="thin cloud"
    )
    assert updated["notes"] == "thin cloud"
    with raises_code(NotFoundError, "occultation_report_not_found"):
        occultations.get_occultation_report(store, 9999)


def test_report_refusals(store: Store) -> None:
    seed_event(store)
    with raises_code(ValidationError, "report_times_required"):
        report(store, "Ana", reappearance_at=None)
    with raises_code(ValidationError, "negative_report_times"):
        report(store, "Ana", outcome="negative")
    with raises_code(ValidationError, "invalid_report_window"):
        report(store, "Ana", reappearance_at="2027-02-28T23:59:55Z")
    with raises_code(ValidationError, "report_duration_too_long"):
        report(
            store,
            "Ana",
            disappearance_at="2027-02-28T23:00:00Z",
            reappearance_at="2027-03-01T01:00:01Z",
        )
    with raises_code(ValidationError, "chord_exceeds_shadow"):
        report(store, "Ana", reappearance_at="2027-03-01T00:00:07Z")
    with raises_code(ValidationError, "datetime_not_second_aligned"):
        report(store, "Ana", disappearance_at="2027-02-28T23:59:55.250000Z")
    with raises_code(ValidationError, "out_of_range"):
        report(store, "Ana", cross_track_offset_km=100_001)
    with raises_code(NotFoundError, "site_not_found"):
        report(store, "Ana", site_code="ghost")
    with raises_code(NotFoundError, "occultation_not_found"):
        report(store, "Ana", event_code="ghost")
    occultations.set_occultation_status(store, actor="ops", code="occ-1", status="cancelled")
    with raises_code(StateError, "event_cancelled"):
        report(store, "Ana")


def test_chord_fit_recovers_known_circle(store: Store) -> None:
    seed_event(store)
    circle_chords(store)
    negative_report(store, "Cid", 80)
    payload = chord_fit(store, code="occ-1")
    assert payload["ok"] is True
    assert payload["diameter_milli_km"] == 100_000
    assert payload["diameter_km"] == "100"
    assert payload["centre_along_track_milli_km"] == 0
    assert payload["centre_cross_track_milli_km"] == 0
    assert payload["residual_rms_milli_km"] == 0
    assert payload["inconsistent_negative_report_ids"] == []


def test_chord_fit_partial_cases(store: Store) -> None:
    seed_event(store)
    payload = chord_fit(store, code="occ-1")
    assert payload["ok"] is False
    assert payload["reason"] == "insufficient_chords"
    circle_chords(store)
    bad = negative_report(store, "Dee", 10)
    payload = chord_fit(store, code="occ-1")
    assert payload["ok"] is False
    assert payload["reason"] == "inconsistent_negatives"
    assert payload["inconsistent_negative_report_ids"] == [bad["id"]]


def test_chord_fit_degenerate_collinear_chords(store: Store) -> None:
    seed_event(store, shadow_width_km=200)
    report(store, "Ana")
    report(
        store,
        "Ben",
        disappearance_at="2027-02-28T23:59:53Z",
        reappearance_at="2027-03-01T00:00:07Z",
    )
    payload = chord_fit(store, code="occ-1")
    assert payload["ok"] is False
    assert payload["reason"] == "degenerate_geometry"


# -- metrics, health, migration ---------------------------------------


def test_metrics_health_prometheus_counts(store: Store) -> None:
    from astrovault.health import health as health_report
    from astrovault.metrics import summary_counts
    from astrovault.metrics_prometheus import render_prometheus as prometheus_text

    assert summary_counts(store)["minor_planets"]["minor_planets"] == 0  # type: ignore[index]
    seed_event(store)
    report(store, "Ana")
    counts = summary_counts(store)["minor_planets"]
    assert isinstance(counts, dict)
    assert counts["minor_planets"] == 1
    assert counts["observed_occultations"] == 1
    assert counts["positive_occultation_reports"] == 1
    health = health_report(store)
    entities = health["counts"]
    assert isinstance(entities, dict)
    assert entities["minor_planets"] == 1
    assert entities["occultation_reports"] == 1
    text = prometheus_text(store)
    assert "astrovault_minor_planets_minor_planets 1" in text
    assert "astrovault_minor_planets_positive_occultation_reports 1" in text


def test_migration_26_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy.db"
    with store_at_schema(path, monkeypatch, 25) as old:
        assert "minor_planets" not in table_names(old)
        make_cerro(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == 30
        names = table_names(upgraded)
        assert {"minor_planets", "occultation_events", "occultation_reports"} <= names
        assert sites.get_site(upgraded, "cerro")["name"] == "Cerro"
        make_planet(upgraded)


# -- CLI end to end ----------------------------------------------------


def test_cli_minor_planet_and_occultation_flow(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    create = (
        "minor-planet create eros --designation 433-Eros --name Eros --status numbered "
        "--semi-major-axis 1.458 --eccentricity 0.223 --inclination 10.83 --node 304.3 "
        "--perihelion 178.9 --mean-anomaly 20 --epoch 2027 --h-magnitude 11.16"
    )
    assert run_cmd(db, create) == 0
    code, payload = json_cmd(db, capsys, "minor-planet position eros --at 2027-03-01T00:00:00Z")
    assert code == 0 and payload["ok"] is True
    code, payload = json_cmd(
        db,
        capsys,
        "minor-planet ephemeris eros --from-date 2027-01-01 --to-date 2027-03-02 --step-days 30",
    )
    assert code == 0 and len(payload["rows"]) == 3
    cli_ok(db, "target create star-1 --name Star --object-type star --ra-deg 150 --dec-deg -30")
    cli_ok(
        db,
        "occultation create occ-1 --minor-planet eros --target star-1 "
        "--predicted-at 2027-03-01T00:00:00Z --shadow-width-km 100 "
        "--shadow-velocity 10 --probability 75",
    )
    code, payload = json_cmd(db, capsys, "occultation chord-fit occ-1")
    assert code == 1 and payload["reason"] == "insufficient_chords"
    report_cmd = (
        "occultation report --event occ-1 --site cerro-alto --observer {name} "
        "--outcome positive --cross-track-offset-km {offset} "
        "--disappearance-at {start} --reappearance-at {end}"
    )
    cli_ok(
        db,
        report_cmd.format(
            name="Ana", offset=0, start="2027-02-28T23:59:55Z", end="2027-03-01T00:00:05Z"
        ),
    )
    cli_ok(
        db,
        report_cmd.format(
            name="Ben", offset=30, start="2027-02-28T23:59:56Z", end="2027-03-01T00:00:04Z"
        ),
    )
    code, payload = json_cmd(db, capsys, "occultation chord-fit occ-1")
    assert code == 0 and payload["diameter_km"] == "100"
    code, payload = json_cmd(db, capsys, "occultation reports --event occ-1")
    assert code == 0 and payload["total"] == 2
    code, payload = json_cmd(db, capsys, "occultation list --minor-planet eros")
    assert code == 0 and payload["total"] == 1
    assert run_cmd(db, "minor-planet status eros lost") == 0
    code, payload = json_cmd(db, capsys, "minor-planet position eros --at 2027-03-01T00:00:00Z")
    assert code == 1 and payload["warnings"] == ["lost_object"]
    assert run_cmd(db, "minor-planet show ghost") == 1


def test_unknown_and_mistyped_element_fields(store: Store) -> None:
    with raises_code(ValidationError, "unknown_element_field"):
        make_planet(store, bogus_element="1")
    with raises_code(ValidationError, "invalid_integer"):
        make_planet(
            store, code="typed", designation="typed", a_milli_au="2500", semi_major_axis=None
        )
    make_planet(store)
    with raises_code(ValidationError, "unknown_element_field"):
        minor_planets.update_minor_planet(store, actor="ops", code="eros", bogus_element=None)


def test_kepler_iteration_bound_is_a_state_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orbits, "KEPLER_MAX_ITERATIONS", 0)
    with raises_code(StateError, "kepler_not_converged"):
        orbits.solve_kepler(1.0, 0.5)


def test_event_update_exact_spellings_and_station(store: Store) -> None:
    seed_event(store)
    row = occultations.update_occultation_event(
        store,
        actor="ops",
        code="occ-1",
        shadow_velocity_milli_km_s=12_500,
        probability_bps=6250,
        shadow_width_km=200,
        predicted_at="2027-03-01T00:01:00Z",
    )
    assert row["shadow_velocity_km_s"] == "12.5"
    assert row["probability_percent"] == "62.5"
    assert row["predicted_at"] == "2027-03-01T00:01:00Z"
    filed = report(store, "Ana", station="dome-2")
    assert filed["station"] == "dome-2"


def test_chord_fit_report_cap(store: Store) -> None:
    seed_event(store)
    store.conn.executemany(
        "INSERT INTO occultation_reports(event_code, site_code, observer, outcome, "
        "cross_track_offset_km, created_at, updated_at) VALUES "
        "('occ-1', 'cerro', ?, 'negative', 90, '2027-01-01T00:00:00Z', "
        "'2027-01-01T00:00:00Z')",
        [(f"observer-{index}",) for index in range(1001)],
    )
    with raises_code(StateError, "too_many_reports"):
        chord_fit(store, code="occ-1")


def test_ephemeris_altitude_limit_without_site(store: Store) -> None:
    make_planet(store)
    payload = ephemeris.minor_planet_ephemeris(
        store,
        code="eros",
        from_date="2027-01-01",
        to_date="2027-01-08",
        min_altitude_deg="35",
    )
    assert payload["site"] is None
    assert payload["min_altitude_deg"] is None
    assert payload["observable_rows"] is None


def test_cli_catalogue_and_report_maintenance(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(
        db,
        "minor-planet create eros --designation 433-Eros --a-milli-au 1458 "
        "--e-micro 223000 --i-milli-deg 10830 --node-milli-deg 304300 "
        "--peri-milli-deg 178900 --mean-anomaly-milli-deg 20000 "
        "--epoch-micro-year 2027000000 --h-milli 11160",
    )
    code, payload = json_cmd(db, capsys, "minor-planet show eros")
    assert code == 0 and payload["designation"] == "433-Eros"
    code, payload = json_cmd(db, capsys, "minor-planet list")
    assert code == 0 and payload["total"] == 1
    cli_ok(db, "minor-planet update eros --notes recovered-in-2027")
    cli_ok(db, "target create star-1 --name Star --object-type star --ra-deg 150 --dec-deg -30")
    cli_ok(
        db,
        "occultation create occ-1 --minor-planet eros --target star-1 "
        "--predicted-at 2027-03-01T00:00:00Z --shadow-width-km 100 "
        "--shadow-velocity-milli-km-s 10000 --probability-bps 7500",
    )
    cli_ok(db, "occultation update occ-1 --probability 80")
    code, payload = json_cmd(db, capsys, "occultation show occ-1")
    assert code == 0 and payload["probability_bps"] == 8000
    cli_ok(
        db,
        "occultation report --event occ-1 --site cerro-alto --observer Ana "
        "--outcome negative --cross-track-offset-km 80",
    )
    code, payload = json_cmd(db, capsys, "occultation report-show 1")
    assert code == 0 and payload["outcome"] == "negative"
    cli_ok(db, "occultation report-update 1 --notes thin-cloud")
    cli_ok(db, "occultation status occ-1 missed")
    code, payload = json_cmd(db, capsys, "occultation show occ-1")
    assert code == 0 and payload["status"] == "missed"
    assert payload["notes"] == ""
