"""Position measurements: spellings, duplicates, gates, series."""

import pytest

from astrovault import position_measurements as pos
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.astrometry_seed import make_measurement, make_solution
from tests.conftest import ACTOR, raises_code


@pytest.fixture()
def astro(astrometry_store: Store) -> Store:
    return astrometry_store


def test_record_by_offsets_resolves_absolute(astro: Store) -> None:
    # pm-1 nominal is RA 150, Dec -30. East offset 3600 arcsec at
    # dec -30 is 3600/cos(30) = 4156.92 arcsec of RA = 1.1547 deg.
    row = make_measurement(astro, ra_offset="3600", dec_offset="-1800")
    assert row["ra_offset_microarcsec"] == 3_600_000_000
    assert row["dec_offset_microarcsec"] == -1_800_000_000
    assert row["offsets_derived"] is False
    assert row["dec_microarcsec"] == -30 * 3_600_000_000 - 1_800_000_000
    assert abs(int(row["ra_microarcsec"]) - round(151.154700538 * 3_600_000_000)) < 10_000
    assert row["epoch"] == "2020" and row["uncertainty_arcsec"] == "0.01"
    assert row["ra_offset_arcsec"] == "3600"


def test_record_absolute_derives_offsets_on_read(astro: Store) -> None:
    row = make_measurement(
        astro,
        ra_offset=None,
        dec_offset=None,
        ra_deg="150.001",
        dec_deg="-29.999",
    )
    assert row["offsets_derived"] is True
    # 0.001 deg RA at dec -30 is 3.6*cos(30) = 3.1177 arcsec east;
    # 0.001 deg Dec is 3.6 arcsec north.
    assert abs(int(row["ra_offset_microarcsec"]) - 3_117_691) < 5
    assert row["dec_offset_microarcsec"] == 3_600_000
    fetched = pos.get_measurement(astro, int(row["id"]))
    assert fetched["ra_offset_microarcsec"] == row["ra_offset_microarcsec"]


def test_position_spelling_refusals(astro: Store) -> None:
    with raises_code(ValidationError, "ambiguous_position"):
        make_measurement(astro, ra_deg="150", dec_deg="-30")
    with raises_code(ValidationError, "position_required"):
        make_measurement(astro, ra_offset=None, dec_offset=None)
    with raises_code(ValidationError, "blank_field"):
        make_measurement(astro, dec_offset=None)  # half an offset pair
    with raises_code(ValidationError, "offset_at_pole"):
        make_measurement(astro, target_code="pole-1", ra_offset="1", dec_offset="0")


def test_duplicate_and_method_distinction(astro: Store) -> None:
    first = make_measurement(astro)
    with raises_code(ConflictError, "position_measurement_exists"):
        make_measurement(astro)
    other_method = make_measurement(astro, method="psf-fit")
    assert other_method["id"] != first["id"]
    catalogue = make_measurement(astro, method="catalogue", instrument_code=None, epoch="2020.0")
    assert catalogue["instrument_code"] is None
    with raises_code(ConflictError, "position_measurement_exists"):
        make_measurement(astro, method="catalogue", instrument_code=None)


def test_instrument_and_solution_gates(astro: Store) -> None:
    with raises_code(StateError, "instrument_not_astrometry"):
        make_measurement(astro, instrument_code="phot-1")
    with raises_code(StateError, "instrument_not_astrometry"):
        make_measurement(astro, instrument_code="spec-1")
    with raises_code(StateError, "instrument_retired"):
        make_measurement(astro, instrument_code="old-cam")
    with raises_code(NotFoundError, "instrument_not_found"):
        make_measurement(astro, instrument_code="ghost")
    with raises_code(NotFoundError, "astrometric_solution_not_found"):
        make_measurement(astro, solution_code="ghost")
    make_solution(astro)
    cited = make_measurement(astro, solution_code="sol-1")
    assert cited["solution_code"] == "sol-1"
    with raises_code(NotFoundError, "target_not_found"):
        make_measurement(astro, target_code="ghost", epoch="2021.0")


def test_list_update_and_series_exclusion(astro: Store) -> None:
    make_measurement(astro, epoch="2022.0")
    suspect = make_measurement(astro, epoch="2020.0", quality="suspect")
    make_measurement(astro, epoch="2021.0", method="manual", instrument_code=None)
    rows, total = pos.list_measurements(astro, target_code="pm-1")
    assert total == 3
    assert [row["epoch"] for row in rows] == ["2020", "2021", "2022"]
    rows, total = pos.list_measurements(astro, method="manual")
    assert total == 1 and rows[0]["instrument_code"] is None
    with raises_code(NotFoundError, "target_not_found"):
        pos.list_measurements(astro, target_code="ghost")
    updated = pos.update_measurement(
        astro, actor=ACTOR, measurement_id=int(suspect["id"]), quality="rejected"
    )
    assert updated["quality"] == "rejected"
    target, series = pos.series_measurements(astro, "pm-1")
    assert target["code"] == "pm-1"
    assert [row["epoch"] for row in series] == ["2021", "2022"]
    _target, widened = pos.series_measurements(astro, "pm-1", include_suspect=True)
    assert len(widened) == 2  # rejected stays excluded even widened
    _target, manual = pos.series_measurements(astro, "pm-1", method="manual")
    assert len(manual) == 1
    with raises_code(NotFoundError, "position_measurement_not_found"):
        pos.get_measurement(astro, 999)
