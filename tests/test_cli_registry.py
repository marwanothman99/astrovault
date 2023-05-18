import json
from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.errors import EnvironmentProblemError, ValidationError
from astrovault.registry_common import list_rows
from astrovault.render import render_rows
from astrovault.store import Store


def run(db: Path, *argv: str) -> int:
    return main(["--db", str(db), "--actor", "ops", *argv])


def test_telescope_and_instrument_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert (
        run(
            db,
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
    capsys.readouterr()
    assert (
        run(
            db,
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
    assert run(db, "telescope", "show", "tel-1") == 0
    assert "operational" in capsys.readouterr().out
    assert main(["--db", str(db), "--json", "telescope", "list", "--site", "cerro-alto"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert run(db, "telescope", "status", "tel-1", "maintenance") == 0
    assert "maintenance" in capsys.readouterr().out
    assert run(db, "telescope", "status", "tel-1", "operational") == 0
    capsys.readouterr()
    assert (
        run(
            db,
            "instrument",
            "create",
            "cam-1",
            "--name",
            "Camera One",
            "--kind",
            "imager",
            "--detector",
            "CCD 4k",
            "--pixel-scale",
            "0.25",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "instrument", "mount", "cam-1", "--telescope", "tel-1") == 0
    assert "mounted" in capsys.readouterr().out
    assert run(db, "instrument", "mount", "cam-1", "--telescope", "tel-1") == 1
    assert "instrument_already_mounted" in capsys.readouterr().err
    assert main(["--db", str(db), "--json", "instrument", "list", "--telescope", "tel-1"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert run(db, "instrument", "unmount", "cam-1") == 0
    capsys.readouterr()
    assert run(db, "instrument", "maintenance", "cam-1", "--on") == 0
    assert "maintenance" in capsys.readouterr().out
    assert run(db, "instrument", "maintenance", "cam-1") == 0
    assert "available" in capsys.readouterr().out
    assert run(db, "instrument", "show", "cam-1") == 0
    capsys.readouterr()
    assert run(db, "instrument", "show", "nowhere") == 1
    assert "instrument_not_found" in capsys.readouterr().err


def test_people_and_audit_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert (
        run(
            db,
            "institution",
            "create",
            "astro-inst",
            "--name",
            "Astronomy Institute",
            "--country",
            "Exampleland",
            "--contact-email",
            "office@example.org",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "institution", "show", "astro-inst") == 0
    assert "active" in capsys.readouterr().out
    assert main(["--db", str(db), "--json", "institution", "list"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert (
        run(
            db,
            "investigator",
            "create",
            "pi-1",
            "--institution",
            "astro-inst",
            "--name",
            "Pat Investigator",
            "--email",
            "pat@example.org",
            "--role",
            "principal-investigator",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "investigator", "show", "pi-1") == 0
    assert "pat@example.org" in capsys.readouterr().out
    assert (
        main(["--db", str(db), "--json", "investigator", "list", "--institution", "astro-inst"])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["total"] == 1
    assert run(db, "investigator", "status", "pi-1", "suspended") == 0
    assert "suspended" in capsys.readouterr().out
    assert run(db, "institution", "status", "astro-inst", "suspended") == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "audit", "list", "--entity", "investigator"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 2
    assert payload["records"][0]["action"] == "investigator.status"
    assert run(db, "audit", "list", "--actor-filter", "ops", "--limit", "2") == 0
    assert "showing 2 of" in capsys.readouterr().out


def test_health_counts_and_empty_render(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    assert (
        run(
            db,
            "site",
            "create",
            "cerro-alto",
            "--name",
            "Cerro Alto",
            "--latitude",
            "0",
            "--longitude",
            "0",
            "--elevation-m",
            "0",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "health") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["schema_version"] == payload["latest_schema_version"] == 2
    assert payload["counts"]["sites"] == 1
    assert payload["counts"]["telescopes"] == 0
    assert payload["counts"]["cycles"] == 0
    assert payload["counts"]["proposals"] == 0
    assert render_rows([], 0) == "no records (total 0)"
    assert run(db, "site", "list", "--search", "nowhere") == 0
    assert "no records (total 0)" in capsys.readouterr().out


def test_allowlist_guards(store: Store) -> None:
    with pytest.raises(EnvironmentProblemError) as caught:
        store.fetch("audit_log; DROP TABLE sites", "x1", "site")
    assert caught.value.code == "unknown_table"
    with pytest.raises(EnvironmentProblemError):
        store.exists("sqlite_master", "x1")
    with pytest.raises(ValidationError) as caught:
        list_rows(
            store,
            "audit_log",
            status=None,
            search=None,
            search_columns=("code",),
            limit=10,
            offset=0,
        )
    assert caught.value.code == "unknown_table"
    with pytest.raises(ValidationError) as caught:
        list_rows(
            store,
            "sites",
            status=None,
            search=None,
            search_columns=("code; DROP TABLE sites",),
            limit=10,
            offset=0,
        )
    assert caught.value.code == "unknown_column"
    with pytest.raises(ValidationError) as caught:
        list_rows(
            store,
            "sites",
            status=None,
            search=None,
            search_columns=("code",),
            limit=10,
            offset=0,
            equality=("status = 'active' OR 1=1 --", "x"),
        )
    assert caught.value.code == "unknown_column"
