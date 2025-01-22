from pathlib import Path

import pytest

from astrovault.errors import EnvironmentProblemError, ValidationError
from astrovault.registry_common import list_rows
from astrovault.render import render_rows
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import SITE_CMD, TELESCOPE_CMD, raises_code, run_cmd, run_json


def test_telescope_and_instrument_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(blank_db, SITE_CMD, capsys=capsys) == 0
    assert run_cmd(blank_db, TELESCOPE_CMD, capsys=capsys) == 0
    assert run_cmd(blank_db, "telescope show tel-1") == 0
    assert "operational" in capsys.readouterr().out
    assert run_json(blank_db, capsys, "telescope list --site cerro-alto")["total"] == 1
    assert run_cmd(blank_db, "telescope status tel-1 maintenance") == 0
    assert "maintenance" in capsys.readouterr().out
    assert run_cmd(blank_db, "telescope status tel-1 operational", capsys=capsys) == 0
    assert (
        run_cmd(
            blank_db,
            'instrument create cam-1 --name "Camera One" --kind imager'
            ' --detector "CCD 4k" --pixel-scale 0.25',
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(blank_db, "instrument mount cam-1 --telescope tel-1") == 0
    assert "mounted" in capsys.readouterr().out
    assert run_cmd(blank_db, "instrument mount cam-1 --telescope tel-1") == 1
    assert "instrument_already_mounted" in capsys.readouterr().err
    assert run_json(blank_db, capsys, "instrument list --telescope tel-1")["total"] == 1
    assert run_cmd(blank_db, "instrument unmount cam-1", capsys=capsys) == 0
    assert run_cmd(blank_db, "instrument maintenance cam-1 --on") == 0
    assert "maintenance" in capsys.readouterr().out
    assert run_cmd(blank_db, "instrument maintenance cam-1") == 0
    assert "available" in capsys.readouterr().out
    assert run_cmd(blank_db, "instrument show cam-1", capsys=capsys) == 0
    assert run_cmd(blank_db, "instrument show nowhere") == 1
    assert "instrument_not_found" in capsys.readouterr().err


def test_people_and_audit_cli(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_cmd(
            blank_db,
            'institution create astro-inst --name "Astronomy Institute"'
            " --country Exampleland --contact-email office@example.org",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(blank_db, "institution show astro-inst") == 0
    assert "active" in capsys.readouterr().out
    assert run_json(blank_db, capsys, "institution list")["total"] == 1
    assert (
        run_cmd(
            blank_db,
            'investigator create pi-1 --institution astro-inst --name "Pat Investigator"'
            " --email pat@example.org --role principal-investigator",
            capsys=capsys,
        )
        == 0
    )
    assert run_cmd(blank_db, "investigator show pi-1") == 0
    assert "pat@example.org" in capsys.readouterr().out
    assert run_json(blank_db, capsys, "investigator list --institution astro-inst")["total"] == 1
    assert run_cmd(blank_db, "investigator status pi-1 suspended") == 0
    assert "suspended" in capsys.readouterr().out
    assert run_cmd(blank_db, "institution status astro-inst suspended") == 0
    payload = run_json(blank_db, capsys, "audit list --entity investigator")
    assert payload["total"] == 2
    assert payload["records"][0]["action"] == "investigator.status"
    assert run_cmd(blank_db, "audit list --actor-filter ops --limit 2") == 0
    assert "showing 2 of" in capsys.readouterr().out


def test_health_counts_and_empty_render(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(blank_db, SITE_CMD) == 0
    payload = run_json(blank_db, capsys, "health")
    assert payload["status"] == "ok"
    assert payload["schema_version"] == payload["latest_schema_version"] == LATEST_VERSION
    assert payload["counts"]["sites"] == 1
    assert payload["counts"]["telescopes"] == 0
    assert payload["counts"]["cycles"] == 0
    assert payload["counts"]["proposals"] == 0
    assert render_rows([], 0) == "no records (total 0)"
    assert run_cmd(blank_db, "site list --search nowhere") == 0
    assert "no records (total 0)" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("table", "search_columns", "equality", "code"),
    [
        ("audit_log", ("code",), None, "unknown_table"),
        ("sites", ("code; DROP TABLE sites",), None, "unknown_column"),
        ("sites", ("code",), ("status = 'active' OR 1=1 --", "x"), "unknown_column"),
    ],
)
def test_allowlist_guards(store: Store, table, search_columns, equality, code) -> None:  # type: ignore[no-untyped-def]
    with raises_code(EnvironmentProblemError, "unknown_table"):
        store.fetch("audit_log; DROP TABLE sites", "x1", "site")
    with pytest.raises(EnvironmentProblemError):
        store.exists("sqlite_master", "x1")
    with raises_code(ValidationError, code):
        list_rows(
            store,
            table,
            status=None,
            search=None,
            search_columns=search_columns,
            limit=10,
            offset=0,
            equality=equality,
        )
