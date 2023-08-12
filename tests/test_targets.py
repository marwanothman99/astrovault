import json
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.coordinates import (
    format_dec_sexagesimal,
    format_ra_sexagesimal,
    parse_dec_sexagesimal,
    parse_ra_sexagesimal,
)
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from astrovault.targets import create_target, get_target, list_targets, set_target_status
from tests.conftest import ACTOR, run_cmd


def seed_target(store: Store, code: str = "m31", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "name": "Andromeda Galaxy",
        "object_type": "galaxy",
        "ra_sexagesimal": "00:42:44.3",
        "dec_sexagesimal": "+41:16:09",
        "magnitude": 3.4,
        "catalogue": "Messier",
    }
    kwargs.update(overrides)
    return create_target(store, **kwargs)  # type: ignore[arg-type]


def test_sexagesimal_parsing_exact() -> None:
    assert parse_ra_sexagesimal("12:00:00") == 180.0
    assert parse_ra_sexagesimal("00:42:44.3") == pytest.approx(10.6845833333)
    assert parse_dec_sexagesimal("-00:30:00") == -0.5  # sign covers whole angle
    assert parse_dec_sexagesimal("+41:16:09") == pytest.approx(41.2691666667)
    assert parse_dec_sexagesimal("-90:00:00") == -90.0
    assert parse_ra_sexagesimal("23:59:59.99") < 360.0
    for bad in ("24:00:00", "12:60:00", "12:00:60", "12:00", "abc", "-01:00:00"):
        with pytest.raises(ValidationError) as caught:
            parse_ra_sexagesimal(bad)
        assert caught.value.code == "invalid_sexagesimal"
    for bad in ("91:00:00", "90:00:01", "12:99:00", "12:00"):
        with pytest.raises(ValidationError):
            parse_dec_sexagesimal(bad)


def test_sexagesimal_formatting_roundtrip() -> None:
    assert format_ra_sexagesimal(180.0) == "12:00:00.00"
    assert format_ra_sexagesimal(0.0) == "00:00:00.00"
    assert format_dec_sexagesimal(-0.5) == "-00:30:00.0"
    assert format_dec_sexagesimal(41.2691666667) == "+41:16:09.0"
    assert format_dec_sexagesimal(-90.0) == "-90:00:00.0"
    for ra in ("00:42:44.30", "23:59:59.99", "06:45:08.92"):
        assert format_ra_sexagesimal(parse_ra_sexagesimal(ra)) == ra
    for dec in ("+41:16:09.0", "-16:42:58.0", "+00:00:00.0"):
        assert format_dec_sexagesimal(parse_dec_sexagesimal(dec)) == dec


def test_target_creation_and_validation(store: Store) -> None:
    target = seed_target(store)
    assert target["ra_deg"] == pytest.approx(10.6845833333)
    assert target["ra_sexagesimal"] == "00:42:44.30"
    assert target["dec_sexagesimal"] == "+41:16:09.0"
    assert target["status"] == "active"
    with pytest.raises(ConflictError) as caught:
        seed_target(store)
    assert caught.value.code == "target_exists"
    cases = [
        ({"ra_deg": 360.0, "ra_sexagesimal": None}, "out_of_range"),
        ({"ra_deg": -1.0, "ra_sexagesimal": None}, "out_of_range"),
        ({"dec_deg": 90.1, "dec_sexagesimal": None}, "out_of_range"),
        ({"magnitude": 41.0}, "out_of_range"),
        ({"object_type": "quasar"}, "invalid_choice"),
        ({"ra_deg": 10.0}, "ambiguous_coordinate"),  # both forms given
        ({"ra_sexagesimal": None}, "coordinate_required"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises(ValidationError) as caught:
            seed_target(store, code=f"bad-{index}", **overrides)
        assert caught.value.code == code
    rows, total = list_targets(store, object_type="galaxy", page=Page(search="Messier"))
    assert total == 1 and rows[0]["code"] == "m31"
    retired = set_target_status(store, actor=ACTOR, code="m31", status="retired")
    assert retired["status"] == "retired"
    assert set_target_status(store, actor=ACTOR, code="m31", status="active")["status"] == "active"
    with pytest.raises(NotFoundError) as caught:
        get_target(store, "nowhere")
    assert caught.value.code == "target_not_found"


def test_target_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    create = (
        "target create m42 --name Orion-Nebula --object-type nebula "
        "--ra 05:35:17.3 --dec=-05:23:28 --magnitude 4.0 --catalogue Messier"
    )
    assert run_cmd(db, create) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "target", "show", "m42"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ra_sexagesimal"] == "05:35:17.30"
    assert payload["dec_sexagesimal"] == "-05:23:28.0"
    assert (
        run_cmd(db, "target create bad-1 --name X --object-type star --ra 25:00:00 --dec-deg 0")
        == 2
    )
    capsys.readouterr()
    assert run_cmd(db, "target show nowhere") == 1
    assert run_cmd(db, "target status m42 retired") == 0
    assert run_cmd(db, "target list --status retired") == 0
    assert "m42" in capsys.readouterr().out
