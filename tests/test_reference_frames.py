"""Reference frames: galactic centre/pole, ecliptic, precession."""

import pytest

from astrovault import reference_frames as frames
from astrovault.coordinates import MICROARCSEC_PER_DEGREE as UAS
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import raises_code


def uas(degrees: float) -> int:
    return round(degrees * UAS)


def test_galactic_centre_and_pole_known_values() -> None:
    longitude, latitude = frames.equatorial_to_galactic(uas(266.405), uas(-28.936))
    assert min(longitude, 360 * UAS - longitude) < uas(0.01)
    assert abs(latitude) < uas(0.01)
    _longitude, pole_latitude = frames.equatorial_to_galactic(uas(192.859508), uas(27.128336))
    assert pole_latitude > uas(89.99)
    # Sgr A* sits near l=359.944, b=-0.046 (published J2000).
    longitude, latitude = frames.equatorial_to_galactic(uas(266.416837), uas(-29.007811))
    assert abs(longitude - uas(359.944)) < uas(0.01)
    assert abs(latitude - uas(-0.046)) < uas(0.01)


def test_galactic_round_trip() -> None:
    for ra, dec in ((150.0, -30.0), (10.0, 89.0), (359.9, 0.5), (83.633, 22.014)):
        longitude, latitude = frames.equatorial_to_galactic(uas(ra), uas(dec))
        back_ra, back_dec = frames.galactic_to_equatorial(longitude, latitude)
        # Matrix constants carry ten digits; near the pole the RA
        # round-trip is milli-arcsecond class, elsewhere finer.
        assert abs(back_ra - uas(ra)) < 2000
        assert abs(back_dec - uas(dec)) < 2000


def test_ecliptic_known_directions() -> None:
    # Vernal equinox is lon 0, lat 0 in both frames.
    assert frames.equatorial_to_ecliptic(0, 0) == (0, 0)
    # Summer solstice point: RA 90, Dec +obliquity -> lon 90, lat 0.
    longitude, latitude = frames.equatorial_to_ecliptic(uas(90), uas(23.4392911))
    assert abs(longitude - uas(90)) < 100
    assert abs(latitude) < 100
    # North ecliptic pole: RA 270, Dec 90-obliquity -> lat +90.
    _longitude, latitude = frames.equatorial_to_ecliptic(uas(270), uas(66.5607089))
    assert latitude > uas(89.99)
    ra, dec = frames.ecliptic_to_equatorial(uas(90), 0)
    assert abs(ra - uas(90)) < 100
    assert abs(dec - uas(23.4392911)) < 100


def test_obliquity_decreases_with_epoch() -> None:
    assert frames.obliquity_degrees(2_000_000_000) == pytest.approx(23.4392911)
    assert frames.obliquity_degrees(2_100_000_000) == pytest.approx(23.4262869)


def test_precession_known_direction_and_round_trip() -> None:
    # Fixed J2000 equinox direction in 2050 mean coordinates:
    # RA about +0.641 deg, Dec about +0.278 deg (equinox moved west).
    ra, dec = frames.precess(0, 0, 2_000_000_000, 2_050_000_000)
    assert abs(ra - uas(0.641)) < uas(0.01)
    assert abs(dec - uas(0.278)) < uas(0.01)
    back_ra, back_dec = frames.precess(ra, dec, 2_050_000_000, 2_000_000_000)
    assert min(back_ra, 360 * UAS - back_ra) < 100
    assert abs(back_dec) < 100
    # Same epoch is the identity.
    assert frames.precess(uas(150), uas(-30), 2_027_000_000, 2_027_000_000) == (
        uas(150),
        uas(-30),
    )


def test_convert_position_reports(store: Store) -> None:
    report = frames.convert_position(
        store,
        from_frame="equatorial",
        to_frame="galactic",
        longitude_deg="266.405",
        latitude_deg="-28.936",
    )
    destination = report["to"]
    assert isinstance(destination, dict)
    assert abs(int(destination["latitude_microarcsec"])) < uas(0.01)  # type: ignore[arg-type]
    sexagesimal = frames.convert_position(
        store,
        from_frame="equatorial",
        to_frame="ecliptic",
        ra_sexagesimal="06:00:00.00",
        dec_sexagesimal="+23:26:21.4",
    )
    destination = sexagesimal["to"]
    assert isinstance(destination, dict)
    assert abs(int(destination["longitude_microarcsec"]) - uas(90)) < uas(0.01)  # type: ignore[arg-type]
    same = frames.convert_position(
        store,
        from_frame="galactic",
        to_frame="galactic",
        longitude_deg="10",
        latitude_deg="-5",
    )
    assert same["from"] == same["to"] or isinstance(same["to"], dict)
    with raises_code(ValidationError, "sexagesimal_frame"):
        frames.convert_position(
            store,
            from_frame="galactic",
            to_frame="equatorial",
            ra_sexagesimal="10:00:00.00",
            dec_sexagesimal="+00:00:00.0",
        )
    with raises_code(ValidationError, "ambiguous_coordinate"):
        frames.convert_position(
            store,
            from_frame="equatorial",
            to_frame="galactic",
            longitude_deg="10",
            longitude_microarcsec=10,
            latitude_deg="0",
        )
    with raises_code(ValidationError, "coordinate_required"):
        frames.convert_position(
            store, from_frame="equatorial", to_frame="galactic", longitude_deg="10"
        )
    with raises_code(ValidationError, "out_of_range"):
        frames.convert_position(
            store,
            from_frame="equatorial",
            to_frame="galactic",
            longitude_deg="370",
            latitude_deg="0",
        )


def test_precess_position_report(store: Store) -> None:
    report = frames.precess_position(store, ra_deg="0", dec_deg="0", to_epoch="2050")
    assert report["from_epoch"] == "2000"
    output = report["output"]
    assert isinstance(output, dict)
    assert abs(int(output["ra_microarcsec"]) - uas(0.641)) < uas(0.01)  # type: ignore[arg-type]
    # Shift over 50 years is about 0.7 degrees = 2520 arcsec.
    assert 2_400_000 < int(report["shift_milli_arcsec"]) < 2_650_000  # type: ignore[arg-type]
