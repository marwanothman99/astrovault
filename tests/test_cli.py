import json
from pathlib import Path

import pytest

from astrovault.cli import main


def run(db: Path, *argv: str) -> int:
    return main(["--db", str(db), *argv])


def test_end_to_end_registry(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert (
        run(
            db,
            "--actor",
            "ops",
            "site",
            "create",
            "cerro-alto",
            "--name",
            "Cerro Alto",
            "--latitude",
            "-30.2",
            "--longitude",
            "-70.7",
            "--elevation-m",
            "2200",
        )
        == 0
    )
    assert "cerro-alto" in capsys.readouterr().out
    assert (
        run(
            db,
            "--actor",
            "ops",
            "telescope",
            "create",
            "tel-1",
            "--site",
            "cerro-alto",
            "--name",
            "Reflector",
            "--aperture-m",
            "2.2",
            "--focal-ratio",
            "8",
            "--mount",
            "equatorial",
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "site", "list"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    assert payload["records"][0]["code"] == "cerro-alto"
    assert run(db, "health") == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


def test_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    # Missing actor on a mutation: unusable input, exit 2.
    assert (
        run(
            db,
            "site",
            "create",
            "x-site",
            "--name",
            "X",
            "--latitude",
            "0",
            "--longitude",
            "0",
            "--elevation-m",
            "0",
        )
        == 2
    )
    assert "actor_required" in capsys.readouterr().err
    # Unknown record: negative answer, exit 1.
    assert run(db, "site", "show", "nowhere") == 1
    assert "site_not_found" in capsys.readouterr().err
    # Invalid code: exit 2, JSON error shape when requested.
    assert main(["--db", str(db), "--json", "site", "show", "BAD CODE"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "invalid_code"
