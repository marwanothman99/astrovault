"""CLI end-to-end for the ``vo`` group: shapes, formats, exit codes."""

import json
import sys
from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import json_cmd, run_cmd, run_json, run_strict, seed_network_cli


@pytest.fixture()
def vo_db(db: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """The shared network seed (m31 target) plus a second target."""
    assert (
        run_cmd(
            db,
            "target create m42 --name Orion --object-type nebula "
            "--ra-deg 83.8 --dec-deg -5.4 --magnitude 4.0",
            capsys=capsys,
        )
        == 0
    )
    return db


def test_tables_and_columns(vo_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = run_json(vo_db, capsys, "vo tables")
    assert payload["total"] == 7
    targets = next(row for row in payload["records"] if row["name"] == "targets")
    assert targets["visible_rows"] == 2
    columns = run_json(vo_db, capsys, "vo columns targets")
    assert columns["total"] == 8
    assert run_cmd(vo_db, "vo columns actors") == 2
    capsys.readouterr()
    assert run_cmd(vo_db, "vo tables --as-of 2027-01-01") == 0
    capsys.readouterr()


def test_cone_and_query_formats(vo_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = json_cmd(vo_db, capsys, "vo cone --ra 10.7 --dec 41.3 --radius-deg 2")
    assert code == 0 and payload["total"] == 1
    assert payload["records"][0]["code"] == "m31"
    assert run_cmd(vo_db, "vo cone --ra 10.7 --dec 41.3 --radius-deg 2 --format votable") == 0
    votable = capsys.readouterr().out
    assert "<VOTABLE" in votable and "<TD>m31</TD>" in votable
    assert run_cmd(vo_db, 'vo query "SELECT code FROM targets ORDER BY code" --format csv') == 0
    assert capsys.readouterr().out == "code\nm31\nm42\n"
    assert (
        run_cmd(vo_db, "vo query \"SELECT code FROM targets WHERE code = 'm42'\" --format json")
        == 0
    )
    assert json.loads(capsys.readouterr().out)["records"] == [{"code": "m42"}]
    # Truncation is a partial answer in every shape.
    assert run_cmd(vo_db, 'vo query "SELECT code FROM targets" --max-rows 1') == 1
    capsys.readouterr()
    assert run_cmd(vo_db, 'vo query "SELECT code FROM targets" --max-rows 1 --format csv') == 1
    assert capsys.readouterr().out == "code\nm31\n"
    # Typed refusals exit 2.
    assert run_cmd(vo_db, 'vo query "SELECT code FROM targets JOIN x"') == 2
    capsys.readouterr()
    assert run_cmd(vo_db, "vo cone --ra 400 --dec 0 --radius-deg 1") == 2
    capsys.readouterr()


def test_query_output_file(vo_db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    output = tmp_path / "result.vot"
    code, payload = json_cmd(
        vo_db,
        capsys,
        " ".join(
            ["vo query", '"SELECT code FROM targets"', "--format votable --output", str(output)]
        ),
    )
    assert code == 0 and payload["format"] == "votable" and payload["row_count"] == 2
    assert "<TD>m42</TD>" in output.read_text()
    if sys.platform != "win32":
        assert oct(output.stat().st_mode)[-3:] == "600"
    cone_output = tmp_path / "cone.csv"
    assert (
        run_cmd(
            vo_db,
            " ".join(["vo cone --ra 10.7 --dec 41.3 --radius-deg 2 --output", str(cone_output)]),
        )
        == 0
    )
    capsys.readouterr()
    assert json.loads(cone_output.read_text())["total"] == 1  # default format json


def test_saved_query_cli_flow(vo_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            vo_db,
            "vo save-query bright --name Bright "
            '--adql "SELECT code FROM targets WHERE magnitude < 5 OR magnitude IS NULL"',
            capsys=capsys,
        )
        == 0
    )
    # Private: anonymous listing hides it, the owner sees it.
    anon = run_json(vo_db, capsys, "vo list-queries")
    assert anon["total"] == 0
    code, mine = json_cmd(vo_db, capsys, "vo list-queries")
    assert code == 0 and mine["total"] == 1
    assert run_cmd(vo_db, "vo show-query bright", actor="someone-else") == 1
    capsys.readouterr()
    assert run_cmd(vo_db, "vo update-query bright --visibility public", capsys=capsys) == 0
    assert run_cmd(vo_db, "vo run-saved bright --format csv", actor="someone-else") == 0
    assert capsys.readouterr().out == "code\nm31\nm42\n"
    code, shown = json_cmd(vo_db, capsys, "vo show-query bright")
    assert code == 0 and shown["run_count"] == 1 and shown["last_run_at"]
    assert run_cmd(vo_db, "vo run-saved bright --max-rows 1") == 1  # truncated
    capsys.readouterr()
    assert run_cmd(vo_db, "vo delete-query bright", actor="someone-else") == 1
    capsys.readouterr()
    assert run_cmd(vo_db, "vo delete-query bright", capsys=capsys) == 0
    assert run_cmd(vo_db, "vo show-query bright") == 1
    capsys.readouterr()


def test_saved_mutations_need_actor_and_strict_permission(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_network_cli(blank_db, capsys)
    assert (
        main(
            [
                "--db",
                str(blank_db),
                "vo",
                "save-query",
                "q1",
                "--name",
                "Q",
                "--adql",
                "SELECT code FROM targets",
            ]
        )
        == 2
    )
    capsys.readouterr()
    assert run_cmd(blank_db, "actor create root --name Root --role admin", capsys=capsys) == 0
    assert (
        run_cmd(blank_db, "actor create watcher --name Watcher --role observer", capsys=capsys) == 0
    )
    save = 'vo save-query q1 --name Q --adql "SELECT code FROM targets"'
    assert run_strict(blank_db, save, actor="watcher") == 1  # observer: read only
    capsys.readouterr()
    assert run_strict(blank_db, save, actor="root") == 0
    capsys.readouterr()
    assert run_strict(blank_db, "vo run-saved q1", actor="watcher") == 1
    capsys.readouterr()
