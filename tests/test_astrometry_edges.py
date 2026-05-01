"""Astrometry edge branches: degenerate designs, caps, spellings."""

import pytest

from astrovault import astrometric_solutions as sol
from astrovault import crossmatch as xm
from astrovault import parallax as par
from astrovault import position_measurements as pos
from astrovault import reference_frames as frames
from astrovault.errors import StateError, ValidationError
from astrovault.store import Store
from tests.astrometry_seed import make_measurement, make_solution
from tests.conftest import ACTOR, raises_code
from tests.test_parallax import seed_parallax_series


@pytest.fixture()
def astro(astrometry_store: Store) -> Store:
    return astrometry_store


def test_update_solution_catalogue_spelling(astro: Store) -> None:
    make_solution(astro)
    updated = sol.update_solution(astro, actor=ACTOR, code="sol-1", reference_catalogue="Gaia DR4")
    assert updated["reference_catalogue"] == "Gaia DR4"


def test_crossmatch_blank_and_list_sources(astro: Store) -> None:
    with raises_code(ValidationError, "blank_field"):
        xm.crossmatch_targets(astro, left_targets=",,", right_catalogue="field-a", radius="5")
    report = xm.crossmatch_targets(
        astro, left_targets=["pm-1"], right_targets=["ref-1"], radius="60"
    )
    assert report["ok"] is True


def test_parallax_reference_epoch_and_degenerate_design(
    astro: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_parallax_series(astro, parallax_mas=100)
    report = par.fit_parallax(astro, "pm-1", reference_epoch="2020")
    assert report["reference_epoch"] == "2020"
    assert abs(int(report["parallax_milli_arcsec"]) - 100) <= 2  # type: ignore[arg-type]
    # Constant zero factors make the design singular: refused,
    # never regularised into a plausible number.
    monkeypatch.setattr(par, "parallax_factors", lambda ra, dec, epoch: (0, 0))
    with raises_code(StateError, "degenerate_parallax_design"):
        par.fit_parallax(astro, "pm-1")


def test_position_notes_only_update_and_series_cap(astro: Store) -> None:
    row = make_measurement(astro)
    updated = pos.update_measurement(
        astro, actor=ACTOR, measurement_id=int(row["id"]), notes="checked"
    )
    assert updated["notes"] == "checked" and updated["quality"] == "good"
    stamp = "2027-01-01T00:00:00Z"
    astro.conn.executemany(
        "INSERT INTO position_measurements (target_code, epoch_micro_year, "
        "ra_microarcsec, dec_microarcsec, uncertainty_milli_arcsec, method, "
        "quality, notes, created_at, updated_at) VALUES "
        "('pm-1', ?, 540000000000, -108000000000, 10, 'manual', 'good', '', ?, ?)",
        [(2_000_000_000 + index, stamp, stamp) for index in range(5001)],
    )
    with raises_code(StateError, "too_many_measurements"):
        pos.series_measurements(astro, "pm-1")


def test_frame_conversion_spellings_and_sources(store: Store) -> None:
    galactic = frames.convert_position(
        store,
        from_frame="galactic",
        to_frame="equatorial",
        longitude_deg="0",
        latitude_deg="0",
    )
    destination = galactic["to"]
    assert isinstance(destination, dict)
    assert abs(int(destination["ra_microarcsec"]) - round(266.405 * 3_600_000_000)) < 36_000_000  # type: ignore[arg-type]
    ecliptic = frames.convert_position(
        store,
        from_frame="ecliptic",
        to_frame="galactic",
        longitude_microarcsec=0,
        latitude_microarcsec=0,
    )
    assert isinstance(ecliptic["to"], dict)
    with raises_code(ValidationError, "ambiguous_coordinate"):
        frames.convert_position(
            store,
            from_frame="equatorial",
            to_frame="galactic",
            ra_sexagesimal="10:00:00.00",
            dec_sexagesimal="-30:00:00.0",
            longitude_deg="150",
        )
    with raises_code(ValidationError, "coordinate_required"):
        frames.convert_position(
            store,
            from_frame="equatorial",
            to_frame="galactic",
            ra_sexagesimal="10:00:00.00",
        )
